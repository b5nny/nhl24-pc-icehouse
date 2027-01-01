// The ratings of the roster that the server gives everybody online, in the player's own game for offline play. The launcher hands over
// the server's list of changes; it is written as one save of ICEHOUSE's own, so Put back the game's roster takes it out again.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using System.Threading.Tasks;
using NHL27Kit.Core;
using NHL27Kit.Launcher.Web;

namespace IceHouseEngine;

sealed partial class Extras
{
    // where a field of the list can be; each of these has one row for one player number
    static readonly string[] ServedTables = { "exhibitionskaterai", "exhibitiongoalieai", "exhibitionskaterequipment", "exhibitiongoalieequipment" };

    sealed record Given(string Name, Dictionary<string, int> Set);

    static Dictionary<int, string> Names(T3Db db)
    {
        var all = new Dictionary<int, string>();
        if (db.Table("exhibitionplayerbiotable") is { } t)
            foreach (int r in RosterHealth.Rows(db, t))
                all[RosterHealth.Int(db, t, r, "game_id")] = string.Join(' ', new[] { "firstname", "lastname" }
                    .Select(n => t.Fields.FirstOrDefault(f => f.Name == n)).Where(f => f != null).Select(f => Convert.ToString(db.Get(t, r, f))?.Trim())).Trim().ToLowerInvariant();
        return all;
    }

    /// <summary>Puts the values in, or (put: false) only looks. What is not as it should be comes back; what the file has no place for is left.</summary>
    static (int Men, int Values, List<string> Wrong) Lay(T3Db db, Dictionary<int, Given> men, Dictionary<int, string> main, bool put)
    {
        var names = Names(db);
        var wrong = new List<string>();
        var done = new HashSet<int>();
        int values = 0;
        foreach (var name in ServedTables)
        {
            if (db.Table(name) is not { } t || t.Fields.All(f => f.Name != "game_id")) continue;
            var fields = t.Fields.ToDictionary(f => f.Name);
            using (put ? db.Batch() : null)
                foreach (int r in RosterHealth.Rows(db, t))
                {
                    int id = RosterHealth.Int(db, t, r, "game_id");
                    // a smaller roster file may have somebody else under his number
                    if (!men.TryGetValue(id, out var man) || names.TryGetValue(id, out var here) && main.TryGetValue(id, out var there) && here != there) continue;
                    foreach (var (field, value) in man.Set)
                    {
                        if (!fields.TryGetValue(field, out var f)) continue;
                        done.Add(id);
                        if (RosterHealth.Int(db, t, r, field) == value) continue;
                        if (!put) { wrong.Add($"{man.Name} {field}"); continue; }
                        db.Set(t, r, f, Convert.ChangeType(value, db.Get(t, r, f).GetType()));
                        values++;
                    }
                }
        }
        return (done.Count, values, wrong);
    }

    public async Task Served(JsonElement list)
    {
        await Reading();
        if (Raw.Count > 0) throw new InvalidOperationException("Save or drop your edits first.");
        if (Do("WriteBlocker") is string { Length: > 0 } no) throw new InvalidOperationException(no);
        string made = list.GetProperty("made").GetString();
        var men = list.GetProperty("players").EnumerateArray().ToDictionary(p => p.GetProperty("id").GetInt32(), p => new Given(p.GetProperty("name").GetString(),
            p.GetProperty("set").EnumerateObject().ToDictionary(v => v.Name, v => v.Value.GetInt32())));
        var main = Names(Db);
        var gone = men.Keys.Where(id => !main.ContainsKey(id)).ToList();
        var other = men.Where(m => m.Value.Name != "" && main.TryGetValue(m.Key, out var n) && n != m.Value.Name.Trim().ToLowerInvariant()).ToList();
        if (men.Count == 0 || gone.Count > 0 || other.Count > men.Count / 50)           // a few men may have been renamed by the player
            throw new InvalidOperationException("The online roster is for another roster than the one in your game.");
        foreach (var m in other) men.Remove(m.Key);
        Say("Writing the ratings of the online roster.", "info");
        F("_writing").SetValue(_h, true);
        try
        {
            string Put(string file, T3Db db, T3Db first) { var (n, v, _) = Lay(db, men, main, true); return $"online roster of {made}: {Num(n, "player")}, {Num(v, "value")}"; }
            string Look(string file, T3Db db) => Lay(db, men, main, false).Wrong is { Count: > 0 } w ? string.Join(", ", w.Take(5)) : null;
            await Task.Run(() => M("WriteRosterDbs").Invoke(_h, BindingFlags.DoNotWrapExceptions, null,
                new object[] { "Online roster", (Func<string, T3Db, T3Db, string>)Put, (Func<string, T3Db, string>)Look, (Action<string>)(text => Console.Error.WriteLine(text)) }, null));
        }
        finally
        {
            F("_writing").SetValue(_h, false);
            Do("AfterWrite");
            Changed();
        }
        Say($"The ratings of the online roster of {made} are in your game, read back and checked.", "good");
    }
}

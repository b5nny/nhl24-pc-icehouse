// X-Factors off in the whole game: every player's six ability fields go to 0, as one save of ICEHOUSE's own on top of all other roster
// changes. What that save wrote over is kept, so the way back is exact, byte for byte. Other roster changes take it out first and put
// it on again after, so it is always the last step. HUT and World of CHEL have their abilities from the server, not from this roster.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using NHL27Kit.Core;
using NHL27Kit.Launcher.Web;

namespace IceHouseEngine;

sealed partial class Extras
{
    static readonly string[] AbilityFields = { "xza", "xsa1", "xsa2", "xsa3", "xsa4", "xsa5" };
    static readonly string[] AbilityTables = { "exhibitionskaterai", "exhibitiongoalieai" };
    // what the game compares between two players online (its "rosterupdate" tables that a roster change can touch)
    static readonly string[] Compared = { "exhibitionskaterai", "exhibitiongoalieai", "exhibitionplayers", "exhibitionplayerbiotable", "exhibitionrostertable",
        "exhibitionteams", "exhibitionteamstrategies", "exhibitionfreeagents", "exhibitionskaterequipment", "exhibitiongoalieequipment", "exhibitiondraftpick" };

    string StoreDir => (string)(typeof(Host).GetProperty("Store", Any) ?? throw new MissingMemberException("Host", "Store")).GetValue(_h);
    public bool XOff => Rollback.IsKept(StoreDir);

    /// <summary>One line per row of every table in Compared, without the abilities.</summary>
    Dictionary<string, List<string>> Picture()
    {
        var all = new Dictionary<string, List<string>>();
        foreach (var name in Compared)
        {
            if (Db.Table(name) is not { } t) continue;
            var fields = t.Fields.Where(f => !(AbilityTables.Contains(name) && AbilityFields.Contains(f.Name))).ToList();
            all[name] = RosterHealth.Rows(Db, t).Select(r => string.Join('\u0001', fields.Select(f => Db.Get(t, r, f)))).ToList();
        }
        return all;
    }

    int AbilitiesLeft() => AbilityTables.Select(n => Db.Table(n)).Where(t => t != null)
        .Sum(t => RosterHealth.Rows(Db, t).Sum(r => AbilityFields.Count(f => RosterHealth.Int(Db, t, r, f) != 0)));

    async Task Reading()
    {
        for (int i = 0; i < 1800; i++, await Task.Delay(100))
            if (Db != null && !(bool)F("_writing").GetValue(_h) && F("_loading").GetValue(_h) is not Task { IsCompleted: false }) return;
        throw new InvalidOperationException("Reading the roster again took too long.");
    }

    /// <summary>The edits that wait for Save stay out of it, and are there again afterwards.</summary>
    async Task Aside(Func<Task> work)
    {
        var waiting = Raw.Cast<object>().ToList();
        Raw.Clear();
        try { await work(); }
        finally
        {
            Raw.Clear();
            foreach (var e in waiting) Raw.Add(e);
            Changed();
        }
    }

    async Task Clear()
    {
        Loaded();
        var before = Picture();
        foreach (var p in ById.Values.Where(p => p.RatingsTable != null).ToList())
        {
            var has = Base(p).Where(v => XFactors.Contains(v.Key) && v.Value is not (null or "" or "0")).Select(v => v.Key).ToList();
            if (has.Count == 0) continue;
            var e = Make(p.GameId);
            foreach (var key in has) e.Values[key] = "0";
            e.Label = (string)Do("Describe", e.It);
        }
        if (Raw.Count == 0) throw new InvalidOperationException("No player in this roster has X-Factors.");
        Rollback.KeepNext = true;
        try
        {
            var save = (Task)Do("SaveToGame");
            for (int i = 0; i < 3 && !save.IsCompleted && Get<object>("_question") is { } q; i++) { Do("Answer", P(q, "id"), "yes"); await Task.Yield(); }     // the player asked for it with the switch
            await save;
        }
        finally { Rollback.KeepNext = false; }
        if (Raw.Count > 0 || Tone != "good" || !XOff) throw new InvalidOperationException("X-Factors stay on: " + P(Get<object>("_status"), "text"));
        await Reading();
        var after = Picture();
        int left = AbilitiesLeft();
        var other = before.Where(t => !after.TryGetValue(t.Key, out var now) || !now.SequenceEqual(t.Value)).Select(t => t.Key).ToList();
        if (left == 0 && other.Count == 0) return;
        Console.Error.WriteLine($"X-Factors: {left} left, other changes in: {string.Join(", ", other)}");
        await PutXBack();                                   // a roster like nobody else's could not be used online
        throw new InvalidOperationException("X-Factors stay on: the roster did not come out as it should, so it was put back.");
    }

    async Task PutXBack()
    {
        Rollback.PutKeptBack(StoreDir);
        Do("ResetRoster");
        Do("EnsureRoster");
        await Reading();
    }

    public async Task SetX(bool off)
    {
        if (off == XOff) return;
        await Reading();
        await Aside(off ? Clear : PutXBack);
        _mine = null;
        _touch("mine");
        Say(off ? "X-Factors are off for every player in this roster." : "X-Factors are back as they were.", "good");
    }

    /// <summary>Around everything else that writes the roster: X-Factors go back first and come off again last, on the roster as it is then.</summary>
    public async Task Under(Func<Task> work)
    {
        if (!XOff) { await work(); return; }
        await Aside(PutXBack);
        object said;
        try { await work(); }
        finally
        {
            said = Get<object>("_status");
            await Aside(Clear);
        }
        F("_status").SetValue(_h, said);                    // what the player pressed is what they read about
        _touch("status");
    }

    public async Task XBackForGood()
    {
        if (XOff) await Aside(PutXBack);
        _mine = null;
        _touch("mine");
    }
}

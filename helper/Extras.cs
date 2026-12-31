// What the launcher adds to ICEHOUSE's roster tools: several trades at once, a check before saving, the player's own edits
// put back after an update, and spreadsheets. All of it ends as ordinary edits in ICEHOUSE's list, so its own save writes them.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Threading.Tasks;
using NHL27Kit.Companion;
using NHL27Kit.Core;
using NHL27Kit.Launcher;
using NHL27Kit.Launcher.Web;

namespace IceHouseEngine;

/// <summary>One entry of ICEHOUSE's list of edits (its class is private).</summary>
readonly struct Edit
{
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly Type T = typeof(Host).GetNestedType("Edit", Any) ?? throw new MissingMemberException("Host", "Edit");
    static FieldInfo F(string n) => T.GetField(n, Any) ?? throw new MissingFieldException("Edit", n);
    static readonly FieldInfo FTeam = F("Team"), FId = F("GameId"), FName = F("Name"), FValues = F("Values"), FSlots = F("Slots"), FLabel = F("Label"),
        FNumber = F("Id"), FTab = F("Tab"), FCode = F("Code");
    public readonly object It;
    public Edit(object it) => It = it;
    public int Team => (int)FTeam.GetValue(It);
    public int GameId => (int)FId.GetValue(It);
    public string Name => (string)FName.GetValue(It);
    public Dictionary<string, string> Values => (Dictionary<string, string>)FValues.GetValue(It);
    public Dictionary<string, int> Slots => (Dictionary<string, int>)FSlots.GetValue(It);
    public string Label { get => (string)FLabel.GetValue(It); set => FLabel.SetValue(It, value); }
    public static Edit Lines(int number, int team, string code, Dictionary<string, int> slots, string label)
    {
        var e = Activator.CreateInstance(T, true);
        FNumber.SetValue(e, number); FTab.SetValue(e, "Lines"); FTeam.SetValue(e, team); FCode.SetValue(e, code);
        FSlots.SetValue(e, slots); FLabel.SetValue(e, label);
        return new Edit(e);
    }
}

sealed partial class Extras
{
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
    const int Full = 40;                                    // the game's limit for one team
    static readonly string[] XFactors = { "xz", "xs1", "xs2", "xs3", "xs4", "xs5" };

    readonly Host _h;
    readonly string _file;
    readonly Action<string> _touch;

    public Extras(Host host, string data, Action<string> touch)
    {
        (_h, _file, _touch) = (host, Path.Combine(data, "my-edits.json"), touch);
        foreach (var name in new[] { "_edits", "_byId", "_byIndex", "_teamRows", "_teams", "_editId", "_cardProblems", "_typed", "_linesDraft", "_xf", "_team" }) F(name);
        foreach (var name in new[] { "BaseValues", "Describe", "PlayerEdit", "ApplyCard", "LineProblems", "SaveToGame", "Say", "Ask", "Answer", "NhlTeams", "LeagueTeams", "Dirty" }) M(name);
    }

    // ---- ICEHOUSE's own state
    static FieldInfo F(string n) => typeof(Host).GetField(n, Any) ?? throw new MissingFieldException("Host", n);
    static MethodInfo M(string n) => typeof(Host).GetMethod(n, Any) ?? throw new MissingMethodException("Host", n);
    T Get<T>(string n) => (T)F(n).GetValue(_h);
    object Do(string n, params object[] a) => M(n).Invoke(_h, a);
    static object P(object o, string n) => o.GetType().GetProperty(n, Any)?.GetValue(o);

    T3Db Db => Get<T3Db>("_db");
    IList Raw => Get<IList>("_edits");
    IEnumerable<Edit> Edits => Raw.Cast<object>().Select(e => new Edit(e));
    Dictionary<int, RosterPlayer> ById => Get<Dictionary<int, RosterPlayer>>("_byId");
    Dictionary<int, RosterPlayer> ByIndex => Get<Dictionary<int, RosterPlayer>>("_byIndex");
    Dictionary<int, List<(int Pi, int Jersey, int Captain, bool Dressed)>> Rows => Get<Dictionary<int, List<(int Pi, int Jersey, int Captain, bool Dressed)>>>("_teamRows");
    IDictionary Teams => Get<IDictionary>("_teams");
    bool Known(int team) => Teams.Contains(team);
    string TeamName(int team) => Known(team) ? (string)P(Teams[team], "Name") : "Free agency";
    int League(int team) => Known(team) ? (int)P(Teams[team], "League") : -1;
    string Code(int team) => Known(team) ? (string)P(Teams[team], "Code") : "FA";
    int[] League0(int league) => ((IEnumerable)Do("LeagueTeams", league)).Cast<object>().Select(t => (int)P(t, "Index")).ToArray();
    Dictionary<string, string> Base(RosterPlayer p) => (Dictionary<string, string>)Do("BaseValues", p);
    static string Num(int n, string one) => n == 1 ? "1 " + one : $"{n:N0} {one}s";

    public Edit? Find(int id) => Edits.Cast<Edit?>().FirstOrDefault(e => e.Value.GameId == id);
    Edit Make(int id) => new(Do("PlayerEdit", id, true));

    /// <summary>After an edit changed by our hand: its words, or out of the list when nothing is left in it.</summary>
    void Settle(int id)
    {
        if (Find(id) is not { } e) return;
        if (e.Values.Count == 0) Raw.Remove(e.It); else e.Label = (string)Do("Describe", e.It);
    }

    void Changed() => Do("Dirty", (object)new[] { "save", "rail", "roster", "roster_card", "lines", "updates", "ratings" });

    public void Say(string text, string tone) =>
        M("Say").Invoke(_h, M("Say").GetParameters().Select((p, i) => i == 0 ? text : i == 1 ? tone : p.DefaultValue).ToArray());

    public string Tone => P(Get<object>("_status"), "tone") as string;

    Task<string> Ask(string title, IEnumerable<string> lines, params (string, string, string)[] buttons) => (Task<string>)Do("Ask", title, lines, buttons);

    void Loaded() { if (Db == null) throw new InvalidOperationException("The roster is still being read."); }

    // ---- the rosters as they will be once everything in the list is saved
    sealed class Man
    {
        public RosterPlayer P;
        public int From, Num, Letter;
        public bool Moved;
        public string Name;
    }

    static (int To, int Num)? MoveOf(Edit? e)
    {
        if (e == null || !e.Value.Values.TryGetValue("move", out var v)) return null;
        var at = v.Split(':');
        return (int.Parse(at[0]), at.Length > 1 && int.TryParse(at[1], out var n) ? n : -1);
    }

    /// <summary>Like ICEHOUSE's save: moves first, then a number or letter typed on the card, which lands on the new team.</summary>
    Dictionary<int, List<Man>> Final(bool edited = true)
    {
        var edits = edited ? Edits.Where(e => e.GameId >= 0).ToDictionary(e => e.GameId) : new();
        var teams = Rows.Keys.ToDictionary(t => t, _ => new List<Man>());
        var placed = new HashSet<int>();
        void Put(RosterPlayer p, int team, int jersey, int captain)
        {
            Edit? e = edits.TryGetValue(p.GameId, out var found) ? found : null;
            bool own = team == p.Team || team < 0;
            var move = own ? MoveOf(e) : null;
            int to = move?.To ?? team;
            if (own) placed.Add(p.GameId);
            if (to < 0) return;
            string Typed(string key) => own && e is { } x && x.Values.TryGetValue(key, out var v) ? v : null;
            if (!teams.TryGetValue(to, out var list)) teams[to] = list = new();
            list.Add(new Man
            {
                P = p, From = team, Moved = move != null && to != team,
                Num = int.TryParse(Typed("num"), out var n) ? n : move is { Num: >= 0 } m ? m.Num : jersey,
                Letter = int.TryParse(Typed("captain"), out var l) ? l : move != null ? 0 : captain,
                Name = ((Typed("first") ?? p.FirstName) + " " + (Typed("last") ?? p.LastName)).Trim(),
            });
        }
        foreach (var (team, rows) in Rows)
            foreach (var r in rows)
                if (ByIndex.TryGetValue(r.Pi, out var p)) Put(p, team, r.Jersey, r.Captain);
        foreach (var e in edits.Values)
            if (!placed.Contains(e.GameId) && MoveOf(e) is { To: >= 0 } && ById.TryGetValue(e.GameId, out var p)) Put(p, -1, p.Jersey, 0);
        return teams;
    }

    /// <summary>ICEHOUSE writes the moves one after another and stops at a full team: whoever makes room goes first.</summary>
    string OrderMoves()
    {
        var left = Edits.Where(e => MoveOf(e) != null).ToList();
        if (left.Count == 0) return null;
        var count = Rows.ToDictionary(t => t.Key, t => t.Value.Count);
        var order = new List<Edit>();
        while (left.Count > 0)
        {
            int i = left.FindIndex(e => MoveOf(e).Value.To is var to && (to < 0 || count.GetValueOrDefault(to) < Full));
            if (i < 0) return TeamName(MoveOf(left[0]).Value.To) + $" would have more than {Full} players. Move somebody off that team too.";
            int into = MoveOf(left[i]).Value.To, from = ById[left[i].GameId].Team;
            if (into >= 0) count[into] = count.GetValueOrDefault(into) + 1;
            if (count.ContainsKey(from)) count[from]--;
            order.Add(left[i]);
            left.RemoveAt(i);
        }
        foreach (var e in order) Raw.Remove(e.It);
        foreach (var e in order) Raw.Add(e.It);
        return null;
    }

    // ---- several trades at once
    public object TradeList(int team)
    {
        Loaded();
        IEnumerable<Man> men;
        if (team >= 0) men = Final().GetValueOrDefault(team) ?? new();
        else
        {
            // a national or all-star team may have him too; that leaves him free all the same
            var on = Final().Values.SelectMany(t => t).Where(m => m.P.Team >= 0 || m.Moved).Select(m => m.P.GameId).ToHashSet();
            var free = Db.Table("exhibitionfreeagents") is { } t ? RosterHealth.Rows(Db, t).Select(r => RosterHealth.Int(Db, t, r, "playerindex")).ToHashSet() : new();
            men = ById.Values.Where(p => !on.Contains(p.GameId) && (p.Indexes.Any(free.Contains) || MoveOf(Find(p.GameId)) is { To: < 0 }
                || p.Team < 0 && Mine.Players.TryGetValue(p.GameId, out var k) && k.Move?[1] < 0)).Select(p => new Man { P = p, Num = -1, From = p.Team, Name = p.Name });
        }
        return men.OrderByDescending(m => m.P.Overall).ThenBy(m => m.Name).Select(m => new
        {
            id = m.P.GameId, name = m.Name, num = m.Num >= 0 ? (int?)m.Num : null, moved = m.Moved,
            pos = Find(m.P.GameId) is { } e && e.Values.TryGetValue("pos", out var pos) ? pos : Roster.PositionNameFull(m.P.PositionPrimary),
            ovr = Find(m.P.GameId) is { } o && o.Values.TryGetValue("ovr", out var ovr) ? int.Parse(ovr) : m.P.Overall,
        }).ToArray();
    }

    /// <summary>The teams to trade between: the NHL, the AHL, then the rest.</summary>
    public object TradeTeams()
    {
        Loaded();
        return new[] { ("NHL", 0), ("AHL", 1), ("Other teams", 2) }.Select(l => new
        {
            league = l.Item1, teams = League0(l.Item2).Select(t => new { id = t, code = Code(t), name = TeamName(t) }).ToArray(),
        }).ToArray();
    }

    public sealed record Step(int Id, int To, int Num);

    /// <summary>All of them or none. Without a number a player keeps his, or gets the nearest free one; near: also when the number asked for is taken.</summary>
    public string Trade(IReadOnlyList<Step> steps, bool near = false)
    {
        Loaded();
        if (steps.Count == 0) throw new InvalidOperationException("Pick at least one player.");
        if (steps.Select(s => s.Id).Distinct().Count() < steps.Count) throw new InvalidOperationException("A player is in the trade twice.");
        var before = steps.ToDictionary(s => s.Id, s => Find(s.Id) is { } e ? new Dictionary<string, string>(e.Values) : null);
        try
        {
            foreach (var s in steps)
            {
                if (!ById.TryGetValue(s.Id, out var p)) throw new InvalidOperationException("A player of this trade is not in the game.");
                if (s.To >= 0 && !Known(s.To)) throw new InvalidOperationException("The game has no such team.");
                if (s.Num > 98) throw new InvalidOperationException(p.Name + ": a number from 0 to 98.");
                var values = Make(s.Id).Values;
                values.Remove("num"); values.Remove("captain"); values.Remove("move");
                if (s.To != p.Team && (s.To >= 0 || Known(p.Team))) values["move"] = s.To + ":" + (s.Num >= 0 ? s.Num.ToString() : "");
                else if (s.Num >= 0) values["num"] = s.Num.ToString();
            }
            var final = Final();
            var notes = new List<string>();
            foreach (var s in steps.Where(s => s.To >= 0).OrderByDescending(s => s.Num))        // the numbers that were asked for, then the others
            {
                var team = final[s.To];
                var me = team.First(m => m.P.GameId == s.Id);
                var other = team.FirstOrDefault(m => m != me && m.Num == me.Num);
                if (other != null && s.Num >= 0 && !near) throw new InvalidOperationException($"{other.Name} wears {me.Num} on {TeamName(s.To)}. Pick another number for {me.Name}.");
                if (other != null || me.Num is < 0 or > 98)
                {
                    int want = Math.Clamp(me.Num, 1, 98);
                    var taken = team.Where(m => m != me).Select(m => m.Num).ToHashSet();
                    me.Num = Enumerable.Range(1, 98).Where(n => !taken.Contains(n)).OrderBy(n => Math.Abs(n - want)).First();
                    notes.Add($"{me.Name} gets {me.Num}" + (other != null ? $" ({other.Name} wears {want})" : ""));
                }
                var values = Make(s.Id).Values;
                if (values.ContainsKey("move")) values["move"] = s.To + ":" + me.Num;
            }
            if (OrderMoves() is { } full) throw new InvalidOperationException(full);
            foreach (var s in steps) Settle(s.Id);
            Changed();
            var text = $"{Num(steps.Count, "player")} moved. Save to game writes it; the teams get new lines then." + (notes.Count > 0 ? " " + string.Join(", ", notes) + "." : "");
            Say(text, "good");
            return text;
        }
        catch
        {
            foreach (var (id, old) in before)
            {
                if (Find(id) is not { } e) continue;
                e.Values.Clear();
                foreach (var kv in old ?? new()) e.Values[kv.Key] = kv.Value;
                Settle(id);
            }
            throw;
        }
    }

    // ---- the check
    public sealed record Problem(string team, string text, bool stop);

    List<Problem> Look(Dictionary<int, List<Man>> teams, IEnumerable<int> which, bool edited)
    {
        var found = new List<Problem>();
        foreach (int team in which.Where(teams.ContainsKey))
        {
            var men = teams[team];
            string name = TeamName(team);
            void Bad(string text, bool stop = false) => found.Add(new(Code(team), name + ": " + text, stop));
            bool Goalie(Man m) => m.P.IsGoalie;
            string Pos(Man m) => edited && Find(m.P.GameId) is { } e && e.Values.TryGetValue("pos", out var v) ? v : Roster.PositionNameFull(m.P.PositionPrimary);
            int goalies = men.Count(Goalie), defence = men.Count(m => !Goalie(m) && Pos(m) is "LD" or "RD" or "D"), forwards = men.Count - goalies - defence;
            if (men.Count > Full) Bad($"{men.Count} players, and the game has room for {Full}.", true);
            if (goalies < 2) Bad(goalies == 0 ? "no goalie." : "only one goalie. A team needs two.", true);
            if (men.Count - goalies < 18) Bad($"only {Num(men.Count - goalies, "skater")}. A team dresses 18.", true);
            else if (forwards < 12) Bad($"only {Num(forwards, "forward")}. Four lines need 12, so somebody plays out of position.");
            else if (defence < 6) Bad($"only {Num(defence, "defenseman").Replace("defensemans", "defensemen")}. Three pairs need 6, so somebody plays out of position.");
            foreach (var g in men.GroupBy(m => m.Num).Where(g => g.Count() > 1).OrderBy(g => g.Key))
                Bad(string.Join(" and ", g.Select(m => m.Name)) + $" wear {g.Key}.");
            var captains = men.Where(m => m.Letter == 1).ToList();
            if (captains.Count > 1) Bad(string.Join(" and ", captains.Select(m => m.Name)) + " are both captain.");
            foreach (var g in men.GroupBy(m => (m.Name.ToLowerInvariant(), Born(m.P))).Where(g => g.Count() > 1))
                Bad(g.First().Name + " is on the team twice.");
        }
        return found;
    }

    string Born(RosterPlayer p)
    {
        var v = Base(p);
        string Part(string k) => (Find(p.GameId) is { } e && e.Values.TryGetValue(k, out var x) ? x : v.GetValueOrDefault(k)) ?? "";
        return Part("b:year") + "-" + Part("b:month") + "-" + Part("b:day");
    }

    /// <summary>What the edits in the list would break (first), and what is odd in the game's rosters already (second).</summary>
    public (List<Problem> New, List<Problem> Old) Check()
    {
        Loaded();
        var all = Final();
        var touched = Edits.Select(e => e.Team).Concat(Edits.Select(e => MoveOf(e)?.To ?? -1)).Where(t => t >= 0).Distinct().ToList();
        var watch = League0(0).Concat(League0(1)).Union(touched).ToList();
        var old = Look(Final(false), watch, false);
        var had = old.Select(p => p.text).ToHashSet();
        var made = Look(all, watch, true).Where(p => !had.Contains(p.text)).ToList();
        foreach (var e in Edits.Where(e => e.Slots != null))
        {
            var gone = e.Slots.Values.Where(v => v >= 0).Distinct().Where(pi => ByIndex.TryGetValue(pi, out var p) && MoveOf(Find(p.GameId)) != null).Select(pi => ByIndex[pi].Name).ToList();
            if (gone.Count > 0) made.Add(new(Code(e.Team), $"{TeamName(e.Team)}: your lines still use {string.Join(", ", gone)}, who {(gone.Count == 1 ? "leaves" : "leave")} the team. The lines would not be saved. Save the trade first, then set the lines.", true));
            made.AddRange(((IEnumerable<string>)Do("LineProblems", e.Slots)).Select(t => new Problem(Code(e.Team), TeamName(e.Team) + ": " + t, t.Contains("can crash"))));
        }
        return (made, old);
    }

    public object CheckNow()
    {
        var (made, old) = Check();
        return new { edits = Raw.Count, made, old };
    }

    // ---- saving, and the player's own edits
    public async Task Save(JsonElement[] a)
    {
        if (a.Length > 0 && a[0].ValueKind == JsonValueKind.Object && a[0].TryGetProperty("id", out var id))
        {
            Do("ApplyCard", id.GetInt32(), a[0].GetProperty("values"), false);
            if (Get<IList>("_cardProblems").Count > 0) { Say("Not saved: something on the player's card can't stay like that.", "bad"); return; }
        }
        if (Raw.Count == 0) return;
        if (OrderMoves() is { } full) { Say("Not saved: " + full, "bad"); return; }
        var made = Check().New;
        if (made.Count > 0)
        {
            var lines = made.OrderByDescending(p => p.stop).Select(p => p.text).ToList();
            if (lines.Count > 8) lines = lines.Take(7).Append($"And {lines.Count - 7} more: press Check on Roster to see them all.").ToList();
            bool stop = made.Any(p => p.stop);
            if (await Ask(stop ? "This can break the game" : "Is this right?", lines, ("Go back", "cancel", "plain"), ("Save anyway", "yes", stop ? "danger" : "primary")) != "yes") return;
        }
        var mine = Snapshot();
        await Under(async () =>
        {
            await (Task)Do("SaveToGame");
            if (Raw.Count == 0 && Tone == "good") Remember(mine);
        });
    }

    public sealed class Kept
    {
        public string First { get; set; }
        public string Last { get; set; }
        public Dictionary<string, string[]> Values { get; set; } = new();       // key: [mine, what the game had before]
        public int[] Move { get; set; }                                          // from, to, number
        public int? Team { get; set; }                                          // where he was with these edits
    }

    public sealed class Book
    {
        public Dictionary<int, Kept> Players { get; set; } = new();
        public Dictionary<int, Dictionary<string, int>> Lines { get; set; } = new();    // team: slot: the player's game id
    }

    public sealed class Store
    {
        public bool On { get; set; } = true;
        public Dictionary<string, Book> Games { get; set; } = new();
    }

    static readonly JsonSerializerOptions Nice = new() { WriteIndented = true, Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };
    Store _store;
    T3Db _seenDb;
    object _mine;

    Store Kept_ => _store ??= Read();

    Store Read()
    {
        try { if (File.Exists(_file)) return JsonSerializer.Deserialize<Store>(File.ReadAllText(_file)) ?? new(); }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException)
        {
            try { File.Copy(_file, _file + ".broken", true); } catch (IOException) { }
        }
        return new();
    }

    void Write()
    {
        File.WriteAllText(_file + ".new", JsonSerializer.Serialize(Kept_, Nice));
        File.Move(_file + ".new", _file, true);
        _mine = null;
        _touch("mine");
    }

    string GameKey => Path.GetFullPath(Get<LauncherSettings>("_s").Install).TrimEnd('\\').ToLowerInvariant();
    Book Mine => Kept_.Games.TryGetValue(GameKey, out var b) ? b : Kept_.Games[GameKey] = new();

    Book Snapshot()
    {
        var b = new Book();
        foreach (var e in Edits)
        {
            if (e.Slots != null)
            {
                b.Lines[e.Team] = e.Slots.ToDictionary(s => s.Key, s => s.Value >= 0 && ByIndex.TryGetValue(s.Value, out var q) ? q.GameId : -1);
                continue;
            }
            if (!ById.TryGetValue(e.GameId, out var p)) continue;
            var was = Base(p);
            var k = new Kept { First = p.FirstName, Last = p.LastName };
            foreach (var (key, v) in e.Values)
                if (key != "move") k.Values[key] = new[] { v, was.GetValueOrDefault(key, "") };
            if (MoveOf(e) is { } m) k.Move = new[] { p.Team, m.To, m.Num };
            b.Players[e.GameId] = k;
        }
        return b;
    }

    /// <summary>What was just saved joins what is kept. A value that is back to what the game had is no longer an edit.</summary>
    void Remember(Book now)
    {
        var book = Mine;
        foreach (var (id, n) in now.Players)
        {
            if (!book.Players.TryGetValue(id, out var k)) book.Players[id] = k = new Kept();
            if (n.Move != null)
            {
                foreach (var key in new[] { "num", "captain" }) k.Values.Remove(key);       // those were for the team he left
                k.Move = new[] { k.Move?[0] ?? n.Move[0], n.Move[1], n.Move[2] };
                if (k.Move[0] == k.Move[1]) k.Move = null;
            }
            if (n.Move != null || ById.ContainsKey(id)) k.Team = n.Move?[1] ?? ById[id].Team;      // a number and a letter are for this team only
            foreach (var (key, v) in n.Values)
            {
                var was = k.Values.TryGetValue(key, out var older) ? older[1] : v[1];
                if (v[0] == was) k.Values.Remove(key); else k.Values[key] = new[] { v[0], was };
            }
            (k.First, k.Last) = (n.Values.TryGetValue("first", out var f) ? f[0] : n.First, n.Values.TryGetValue("last", out var l) ? l[0] : n.Last);
            if (k.Values.Count == 0 && k.Move == null) book.Players.Remove(id);
        }
        foreach (var (team, slots) in now.Lines) book.Lines[team] = slots;
        foreach (var team in now.Players.Values.Where(p => p.Move != null).SelectMany(p => p.Move.Take(2)).Distinct())
            if (!now.Lines.ContainsKey(team)) book.Lines.Remove(team);                      // the save gave these teams new lines
        Write();
    }

    /// <summary>The kept edits that the game does not have now, as edits in the list, and what could not go back.</summary>
    (int Back, List<string> Left) PutBack(bool look)
    {
        var left = new List<string>();
        int back = 0;
        var book = Mine;
        var moves = new List<Step>();
        foreach (var (id, k) in book.Players)
        {
            if (k.Move == null || !ById.TryGetValue(id, out var p) || p.Team == k.Move[1] || p.Team < 0 && k.Move[1] < 0) continue;
            if (p.Team == k.Move[0]) moves.Add(new(id, k.Move[1], k.Move[2]));
            else left.Add($"{p.Name} is with {TeamName(p.Team)} now, so your trade to {TeamName(k.Move[1])} stays off");
        }
        back += moves.Count;
        if (!look)
        {
            // together, so that players who swapped teams can swap numbers too; one by one when that does not fit
            bool all = moves.Count == 0;
            try { if (!all) Trade(moves, true); all = true; } catch (InvalidOperationException) { }
            foreach (var m in all ? new List<Step>() : moves)
                try { Trade(new[] { m }, true); }
                catch (InvalidOperationException e) { back--; left.Add(ById[m.Id].Name + ": " + e.Message); }
        }
        foreach (var (id, k) in book.Players)
        {
            if (!ById.TryGetValue(id, out var p) || !(Same(p.LastName, k.Last) || Same(p.LastName, k.Values.TryGetValue("last", out var was) ? was[1] : k.Last)))
            {
                left.Add($"{k.First} {k.Last} is not in the game any more");
                continue;
            }
            var now = Base(p);
            var want = k.Values.Where(v => now.TryGetValue(v.Key, out var have) && have != v.Value[0] && (v.Key is not ("num" or "captain") || k.Team is null || k.Team == p.Team)).ToDictionary(v => v.Key, v => v.Value[0]);
            if (want.Count == 0) continue;
            if (look) { back++; continue; }
            var bad = Put(id, want);
            if (bad.Count < want.Count) back++;
            left.AddRange(bad.Select(b => p.Name + ": " + b));
        }
        foreach (var (team, slots) in book.Lines)
        {
            if (!Known(team)) continue;
            var (_, have) = RosterLines.ReadTeam(Db, team);
            var on = Final().GetValueOrDefault(team, new()).Select(m => m.P.GameId).ToHashSet();
            var ids = have.ToDictionary(s => s.Key, s => s.Value >= 0 && ByIndex.TryGetValue(s.Value, out var q) ? q.GameId : -1);
            var plan = Fill(slots, ids, on);
            if (plan == null) { if (!look) left.Add($"Your lines of {TeamName(team)}: too many of the players have left"); continue; }
            var next = new Dictionary<string, int>(have);
            foreach (var (slot, id) in plan) if (next.ContainsKey(slot)) next[slot] = id < 0 ? -1 : ById[id].PlayerIndex;
            int places = next.Count(s => have[s.Key] != s.Value);
            if (places == 0) continue;
            back++;
            if (look) continue;
            foreach (var e in Edits.Where(e => e.Slots != null && e.Team == team).ToList()) Raw.Remove(e.It);
            int number = Get<int>("_editId") + 1;
            F("_editId").SetValue(_h, number);
            Raw.Add(Edit.Lines(number, team, Code(team), next, places == 1 ? "1 place changed" : places + " places changed").It);
        }
        if (!look) Changed();
        return (back, left);
    }

    static bool Same(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

    /// <summary>The kept lines, with somebody of the update's lines in the place of each player who has left. Special teams take only
    /// men of those lines: the game can crash at puck drop when one of them has no line of his own. Null when nobody fits.</summary>
    Dictionary<string, int> Fill(Dictionary<string, int> mine, Dictionary<string, int> now, HashSet<int> on)
    {
        static bool Even(string slot) => RosterLines.Category(slot) is "l" or "g";
        var plan = mine.Where(s => now.ContainsKey(s.Key)).ToDictionary(s => s.Key, s => s.Value);
        var instead = new Dictionary<int, int>();
        foreach (var slot in plan.Keys.OrderBy(s => Even(s) ? 0 : 1).ToList())
        {
            int left = plan[slot];
            if (left < 0 || on.Contains(left)) continue;
            var kind = RosterLines.Category(slot);
            var used = plan.Where(s => RosterLines.Category(s.Key) == kind).Select(s => s.Value).ToHashSet();
            int was = ById.TryGetValue(left, out var gone) ? gone.PositionPrimary : -1;
            var from = Even(slot) ? now.Where(s => RosterLines.Category(s.Key) == kind) : plan.Where(s => Even(s.Key) && gone != null && ById.TryGetValue(s.Value, out var p) && p.IsGoalie == gone.IsGoalie);
            int pick = from.Where(s => s.Value >= 0 && on.Contains(s.Value) && !used.Contains(s.Value))
                .OrderByDescending(s => Even(slot) ? s.Key == slot : instead.GetValueOrDefault(left, -1) == s.Value)
                .ThenByDescending(s => ById[s.Value].PositionPrimary == was).ThenByDescending(s => ById[s.Value].Overall).Select(s => s.Value).DefaultIfEmpty(-1).First();
            if (pick < 0) return null;
            plan[slot] = pick;
            if (Even(slot)) instead[left] = pick;
        }
        return plan;
    }

    /// <summary>Values onto a player's card by ICEHOUSE's rules. Gives back what it refused, in words.</summary>
    List<string> Put(int id, Dictionary<string, string> want)
    {
        var bad = new List<string>();
        var rest = new Dictionary<string, string>(want);
        if (rest.Remove("num", out var num))                    // ICEHOUSE compares with the old team; ours sees trades and swaps
        {
            if (!int.TryParse(num, out var n) || n is < 0 or > 98) bad.Add("number: from 0 to 98");
            else
            {
                var team = Final().Values.FirstOrDefault(t => t.Any(m => m.P.GameId == id && m.P.Team == (m.Moved ? m.From : m.P.Team)));
                var other = team?.FirstOrDefault(m => m.P.GameId != id && m.Num == n);
                if (other != null) bad.Add($"number {n}: {other.Name} wears it");
                else SetNumber(id, n);
            }
        }
        if (rest.Count == 0) return bad;
        bool Took(string k, string v) => Find(id) is { } e && e.Values.TryGetValue(k, out var x) ? x == v : Base(ById[id]).GetValueOrDefault(k) == v;
        void Card(Dictionary<string, string> form, bool keep) => Do("ApplyCard", id, JsonSerializer.SerializeToElement(form), keep);
        Card(rest, true);
        if (rest.All(v => Took(v.Key, v.Value))) return bad;
        var typed = F("_typed").GetValue(_h);
        foreach (var group in rest.GroupBy(v => XFactors.Contains(v.Key) ? "x" : v.Key))
        {
            F("_cardProblems").SetValue(_h, new List<object>());
            Card(group.ToDictionary(v => v.Key, v => v.Value), false);
            if (Get<IList>("_cardProblems").Cast<object>().FirstOrDefault() is { } why) bad.Add(Word(group.First().Key) + ": " + P(why, "text"));
        }
        F("_cardProblems").SetValue(_h, new List<object>());
        F("_typed").SetValue(_h, typed);
        return bad;
    }

    void SetNumber(int id, int n)
    {
        var p = ById[id];
        var values = Make(id).Values;
        if (MoveOf(Find(id)) is { } m) { values["move"] = m.To + ":" + n; values.Remove("num"); }
        else if (Base(p).GetValueOrDefault("num") == n.ToString()) values.Remove("num");
        else values["num"] = n.ToString();
        Settle(id);
    }

    string Word(string key) => Columns(true).Concat(Columns(false)).Concat(Card()).FirstOrDefault(c => c.Key == key).Label?.ToLowerInvariant() ?? (XFactors.Contains(key) ? "X-Factors" : key);

    /// <summary>Around an update or new ratings: when it went into the game, the player's own edits go back in the same go.</summary>
    public async Task Around(Func<Task> update)
    {
        var before = Db;
        await update();
        if (Db == null || ReferenceEquals(before, Db) || Tone != "good" || !Kept_.On) return;
        await Restore();
    }

    public async Task Restore()
    {
        Loaded();
        if (Raw.Count > 0) throw new InvalidOperationException("Save or drop your edits first.");
        var said = P(Get<object>("_status"), "text") as string;
        F("_linesDraft").SetValue(_h, null);
        var (back, left) = PutBack(false);
        if (OrderMoves() is { } full) left.Add(full);
        string tail = left.Count > 0 ? " Not put back: " + string.Join("; ", left.Take(6)) + (left.Count > 6 ? $" and {left.Count - 6} more" : "") + "." : "";
        if (Raw.Count > 0)
        {
            var bad = Check().New.Where(p => p.stop).Select(p => p.text).ToList();
            if (bad.Count > 0) tail += " Your edits leave a gap now: " + string.Join(" ", bad.Take(3)) + " Mend it on Roster before you play.";
            var save = (Task)Do("SaveToGame");
            for (int i = 0; i < 3 && !save.IsCompleted && Get<object>("_question") is { } q; i++) { Do("Answer", P(q, "id"), "yes"); await Task.Yield(); }     // the player said yes to the update already
            await save;
            if (Raw.Count > 0 || Tone != "good") { Say("Your own edits did not go back: " + P(Get<object>("_status"), "text") + tail, "bad"); return; }
        }
        _mine = null;
        _touch("mine");
        Say(back > 0 ? $"In your game, with {Num(back, "edit")} of your own put back.{tail}" : (string.IsNullOrEmpty(said) ? "Nothing to put back." : said) + tail, tail != "" ? "caution" : "good");
    }

    /// <summary>The game's own roster is back: nothing of the player's is kept, but a copy of the list stays beside it.</summary>
    public void Forget()
    {
        if (Tone != "good" || !Kept_.Games.TryGetValue(GameKey, out var b) || b.Players.Count + b.Lines.Count == 0) return;
        File.Copy(_file, _file + ".before-undo", true);
        Kept_.Games.Remove(GameKey);
        Write();
    }

    public void ForgetOne(string id)
    {
        var at = id.Split(':');
        if (at[0] == "lines") Mine.Lines.Remove(int.Parse(at[1])); else Mine.Players.Remove(int.Parse(at[1]));
        Write();
    }

    public void Keep(bool on) { Kept_.On = on; Write(); }

    /// <summary>For the page: what is kept, and how much of it the game has lost.</summary>
    public object Slice()
    {
        if (Db == null) return new { on = Kept_.On, items = Array.Empty<object>(), missing = 0, xoff = XOff };
        if (_mine != null && ReferenceEquals(_seenDb, Db)) return _mine;
        _seenDb = Db;
        var items = Mine.Players.Where(k => ById.ContainsKey(k.Key)).Select(k => new
        {
            id = "player:" + k.Key, code = Code(ById[k.Key].Team), label = $"{k.Value.First} {k.Value.Last}: " + string.Join(", ", (k.Value.Move == null ? Array.Empty<string>()
                : new[] { k.Value.Move[1] < 0 ? "released" : "traded to " + TeamName(k.Value.Move[1]) }).Concat(k.Value.Values.Keys.Select(Word).Distinct())),
        }).Concat(Mine.Lines.Select(l => new { id = "lines:" + l.Key, code = Code(l.Key), label = TeamName(l.Key) + ": lines" })).ToArray();
        return _mine = new { on = Kept_.On, items, missing = Raw.Count == 0 && items.Length > 0 ? PutBack(true).Back : 0, xoff = XOff };
    }

    public bool Stale => _seenDb != null && !ReferenceEquals(_seenDb, Db);

    // ---- spreadsheets: rows out, rows in. The launcher makes the .xlsx file of them.
    static readonly (string Key, string Label)[] Plain =
    {
        ("first", "First name"), ("last", "Last name"), ("team", "Team"), ("num", "Number"), ("pos", "Position"), ("pos2", "2nd position"), ("shoots", "Shoots"),
        ("captain", "Letter"), ("height", "Height (in)"), ("weight", "Weight (lb)"), ("ovr", "Overall"), ("nick", "Nickname"), ("birthplace", "Birthplace"),
    };

    static IEnumerable<object> More => ((Array)F("More").GetValue(null)).Cast<object>().Where(m => (string)P(m, "Group") != "Trade protection");

    static IEnumerable<(string Key, string Label)> Card() => Plain.Concat(More.Select(m => ("b:" + P(m, "Field"), P(m, "Group") + ": " + P(m, "Label"))));

    static IEnumerable<(string Key, string Label)> Columns(bool goalie) =>
        (((string Group, (string Key, string Label)[] Items)[])F(goalie ? "GoalieGroups" : "SkaterGroups").GetValue(null)).SelectMany(g => g.Items);

    static string Kind(string key) => key.StartsWith("b:") ? P(((Array)F("More").GetValue(null)).Cast<object>().First(m => "b:" + P(m, "Field") == key), "Kind").ToString() : "";

    /// <summary>Team names as the sheet has them. Two teams of one name get their code or number behind it.</summary>
    Dictionary<int, string> TeamWords()
    {
        var words = new Dictionary<int, string>();
        var used = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (int t in League0(0).Concat(League0(1)).Concat(Teams.Keys.Cast<int>().OrderBy(t => t)).Distinct())
        {
            var name = TeamName(t).Trim();
            words[t] = new[] { name, $"{name} ({Code(t)})", $"{name} ({t})" }.First(n => n.Length > 0 && used.Add(n));
        }
        return words;
    }

    string Fingerprint()
    {
        var all = new StringBuilder();
        foreach (var (t, rows) in Rows.OrderBy(r => r.Key)) foreach (var r in rows) all.Append($"{t},{r.Pi},{r.Jersey},{r.Captain};");
        foreach (var p in ById.Values.OrderBy(p => p.GameId)) all.Append($"{p.GameId},{p.Overall},{p.LastName};");
        return Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(all.ToString()))).Substring(0, 16);
    }

    IList Abilities => (IList)F("_xf").GetValue(_h);
    string Ability(string id) => id is null or "" or "0" ? "" : Abilities?.Cast<object>().FirstOrDefault(a => P(a, "Id").ToString() == id) is { } x ? (string)P(x, "Name") : id;

    Dictionary<string, string> Now(RosterPlayer p, Dictionary<int, (int Team, int Num, int Letter)> places)
    {
        var v = Base(p);
        if (Find(p.GameId) is { } e) foreach (var kv in e.Values) if (v.ContainsKey(kv.Key)) v[kv.Key] = kv.Value;
        if (places.TryGetValue(p.GameId, out var at)) { v["team"] = at.Team.ToString(); v["num"] = at.Num.ToString(); v["captain"] = at.Letter.ToString(); }
        else { v["team"] = "-1"; v["num"] = ""; v["captain"] = "0"; }
        return v;
    }

    /// <summary>Where each player will play: his own team (not a national team he is on as well).</summary>
    Dictionary<int, (int Team, int Num, int Letter)> Places()
    {
        var at = new Dictionary<int, (int, int, int)>();
        foreach (var (team, men) in Final())
            foreach (var m in men) if (m.Moved || m.From == m.P.Team) at[m.P.GameId] = (team, m.Num, m.Letter);
        return at;
    }

    object Cell(string key, string v, Dictionary<int, string> teams)
    {
        if (v is null or "") return null;
        if (key == "team" || Kind(key) == "Team") return int.TryParse(v, out var t) && teams.TryGetValue(t, out var name) ? name : key == "team" ? "Free agent" : "Undrafted";
        if (key == "captain") return v == "1" ? "C" : v == "2" ? "A" : null;
        if (Kind(key) == "Bool") return v == "1" ? "Yes" : "No";
        if (XFactors.Contains(key)) return Ability(v) is { Length: > 0 } a ? a : null;
        return key is not ("first" or "last" or "nick" or "birthplace") && int.TryParse(v, out var n) ? n : v;
    }

    public object SheetOut(string scope)
    {
        Loaded();
        var teams = TeamWords();
        var places = Places();
        var wanted = scope == "team" ? new[] { Get<int>("_team") } : scope == "nhl" ? League0(0) : League0(0).Concat(League0(1)).ToArray();
        var order = wanted.Select((t, i) => (t, i)).ToDictionary(x => x.t, x => x.i);
        var men = places.Where(p => order.ContainsKey(p.Value.Team)).OrderBy(p => order[p.Value.Team]).ThenByDescending(p => ById[p.Key].Overall).Select(p => ById[p.Key]).ToList();
        var now = men.ToDictionary(p => p.GameId, p => Now(p, places));
        var card = Card().Where(c => c.Key == "team" || now.Values.Any(v => v.ContainsKey(c.Key))).ToList();
        object Row(RosterPlayer p, IEnumerable<string> keys, bool name)
        {
            var row = new List<object> { p.GameId };
            if (name) { row.Add((now[p.GameId]["first"] + " " + now[p.GameId]["last"]).Trim()); row.Add(Cell("team", now[p.GameId]["team"], teams)); }
            row.AddRange(keys.Select(k => Cell(k, now[p.GameId].GetValueOrDefault(k), teams)));
            return row;
        }
        object Sheet(string name, IEnumerable<RosterPlayer> who, IEnumerable<(string Key, string Label)> cols, bool names)
        {
            var c = cols.ToList();
            return new { name, rows = new object[] { (names ? new[] { "ID", "Name", "Plays for" } : new[] { "ID" }).Concat(c.Select(x => x.Label)).ToArray() }.Concat(who.Select(p => Row(p, c.Select(x => x.Key), names))).ToArray() };
        }
        return new
        {
            players = men.Count,
            sheets = new[]
            {
                Sheet("Players", men, card, false),
                Sheet("Skaters", men.Where(p => p.RatingsTable != null && !p.IsGoalie), Columns(false), true),
                Sheet("Goalies", men.Where(p => p.IsGoalie), Columns(true), true),
                Sheet("X-Factors", men.Where(p => p.RatingsTable != null), XFactors.Select((k, i) => (k, i == 0 ? "Zone" : "Superstar " + i)), true),
                new { name = "About", rows = new object[]
                {
                    new object[] { "NHL 24 Icehouse roster" }, new object[] { "Change any cell but ID, save, then use Bring in a file on Roster." },
                    new object[] { "An empty cell changes nothing. Write none to clear one." },
                    new object[] { "Another team in Team moves the player. Letter is C, A or none." },
                    new object[] { "Formulas are refused: paste them as values." }, new object[] { "Roster", Fingerprint() },
                } },
            },
        };
    }

    static string Text(JsonElement c) => c.ValueKind switch
    {
        JsonValueKind.String => c.GetString().Trim(),
        JsonValueKind.Number => c.TryGetInt64(out var n) ? n.ToString() : c.GetDouble() is var d && d == Math.Floor(d) ? ((long)d).ToString() : c.GetRawText(),
        JsonValueKind.True => "Yes", JsonValueKind.False => "No", _ => "",
    };

    /// <summary>A cell as the card's own value; throws with the reason when it can't be one.</summary>
    string Value(string key, string text, Dictionary<string, List<int>> teams)
    {
        bool none = Same(text, "none");
        if (key == "team" || Kind(key) == "Team")
        {
            if (none || Same(text, "Free agent") || Same(text, "Undrafted")) return "-1";
            if (!teams.TryGetValue(text, out var hit)) throw new FormatException($"there is no team called {text}");
            return hit.Count == 1 ? hit[0].ToString() : throw new FormatException($"{text} can be more than one team: write its name");
        }
        if (key == "captain") return none ? "0" : Same(text, "C") ? "1" : Same(text, "A") ? "2" : throw new FormatException("the letter is C, A or none");
        if (Kind(key) == "Bool") return Same(text, "Yes") || text == "1" ? "1" : Same(text, "No") || none || text == "0" ? "0" : throw new FormatException("Yes or No");
        if (XFactors.Contains(key))
            return none ? "0" : Abilities?.Cast<object>().FirstOrDefault(a => Same((string)P(a, "Name"), text)) is { } x ? P(x, "Id").ToString() : throw new FormatException($"there is no X-Factor called {text}");
        if (key is "pos" or "pos2") return none ? "" : text.ToUpperInvariant();
        if (key == "shoots") return text.ToUpperInvariant() is "L" or "LEFT" ? "L" : text.ToUpperInvariant() is "R" or "RIGHT" ? "R" : throw new FormatException("L or R");
        return none && key is "nick" or "birthplace" ? "" : text;
    }

    /// <summary>Everything that differs from the roster becomes an edit; nothing is in the game until Save.</summary>
    public async Task<object> SheetIn(JsonElement book)
    {
        Loaded();
        var problems = new List<string>();
        var sheets = book.EnumerateObject().ToDictionary(s => s.Name, s => s.Value.EnumerateArray().Select(r => r.EnumerateArray().Select(Text).ToArray()).ToList(), StringComparer.OrdinalIgnoreCase);
        var about = sheets.GetValueOrDefault("About")?.FirstOrDefault(r => r.Length > 1 && r[0] == "Roster");
        if (about != null && about[1] != Fingerprint() && await Ask("The roster has changed since this file was made",
            new[] { "Where the file differs from the game now, the file wins. That can take back trades, numbers and ratings of a newer update." },
            ("Go back", "cancel", "plain"), ("Use the file", "yes", "primary")) != "yes") return null;

        var known = new (string Name, (string Key, string Label)[] Cols)[]
        {
            ("Players", Card().ToArray()), ("Skaters", Columns(false).ToArray()), ("Goalies", Columns(true).ToArray()),
            ("X-Factors", XFactors.Select((k, i) => (k, i == 0 ? "Zone" : "Superstar " + i)).ToArray()),
        };
        if (!known.Any(k => sheets.ContainsKey(k.Name))) throw new InvalidOperationException("That file has none of the sheets Players, Skaters, Goalies or X-Factors. Save one from here first and change that.");
        var words = TeamWords();
        var teams = new Dictionary<string, List<int>>(StringComparer.OrdinalIgnoreCase);
        foreach (var (t, w) in words) teams[w] = new() { t };
        foreach (var g in words.Keys.Where(t => Code(t)?.Length > 0).GroupBy(Code, StringComparer.OrdinalIgnoreCase)) teams.TryAdd(g.Key, League0(0).Intersect(g).Any() ? League0(0).Intersect(g).ToList() : g.ToList());
        var places = Places();
        var wants = new Dictionary<int, Dictionary<string, string>>();
        foreach (var (sheet, cols) in known)
        {
            if (!sheets.TryGetValue(sheet, out var rows) || rows.Count == 0) continue;
            int at = Array.FindIndex(rows[0], h => Same(h, "ID"));
            if (at < 0) { problems.Add($"{sheet}: the ID column is missing, so nothing of this sheet was used"); continue; }
            var map = rows[0].Select((h, i) => (Col: cols.FirstOrDefault(c => Same(c.Label, h)), I: i)).Where(c => c.Col.Key != null).ToList();
            foreach (var h in rows[0].Where(h => h != "" && !Same(h, "ID") && !Same(h, "Name") && !Same(h, "Plays for") && !cols.Any(c => Same(c.Label, h)))) problems.Add($"{sheet}: the column {h} is not known and was left out");
            var seen = new HashSet<int>();
            for (int r = 1; r < rows.Count; r++)
            {
                var row = rows[r];
                if (row.All(c => c == "")) continue;
                string where = $"{sheet}, row {r + 1}";
                if (at >= row.Length || !int.TryParse(row[at], out var id) || !ById.TryGetValue(id, out var p)) { problems.Add(where + ": no player has this ID"); continue; }
                if (!seen.Add(id)) { problems.Add($"{where}: {p.Name} is in the sheet twice; the first row counts"); continue; }
                Dictionary<string, string> now = null;
                foreach (var (col, i) in map)
                {
                    if (i >= row.Length || row[i] == "") continue;
                    now ??= Now(p, places);
                    if (!now.ContainsKey(col.Key)) continue;
                    if (Same(Cell(col.Key, now[col.Key], words)?.ToString() ?? "", row[i]) && !(col.Key is "first" or "last" or "nick" or "birthplace" && now[col.Key] != row[i])) continue;
                    try
                    {
                        var v = Value(col.Key, row[i], teams);
                        if (v == now[col.Key]) continue;
                        if (!wants.TryGetValue(id, out var want)) wants[id] = want = new();
                        want[col.Key] = v;
                    }
                    catch (FormatException e) { problems.Add($"{where}, {p.Name}: {e.Message}"); }
                }
            }
        }

        var done = new HashSet<int>();
        // trades: together first, because a number may come free only with the other half of the trade
        var steps = wants.Where(w => w.Value.ContainsKey("team")).Select(w => new Step(w.Key, int.Parse(w.Value["team"]), w.Value.TryGetValue("num", out var n) && int.TryParse(n, out var x) ? x : -1)).ToList();
        foreach (var s in steps) { wants[s.Id].Remove("team"); wants[s.Id].Remove("num"); }
        if (steps.Count > 0)
            try { Trade(steps); done.UnionWith(steps.Select(s => s.Id)); }
            catch (InvalidOperationException)
            {
                foreach (var s in steps)
                    try { Trade(new[] { s }); done.Add(s.Id); }
                    catch (InvalidOperationException e) { problems.Add($"{ById[s.Id].Name}: {e.Message}"); }
            }
        // numbers: all of them, then the ones that clash go back
        var numbers = wants.Where(w => w.Value.ContainsKey("num")).Select(w => (Id: w.Key, Num: w.Value["num"], Was: places.TryGetValue(w.Key, out var a) ? a.Num : -1)).ToList();
        foreach (var n in numbers.ToList())
        {
            wants[n.Id].Remove("num");
            if (int.TryParse(n.Num, out var x) && x is >= 0 and <= 98 && n.Was >= 0) SetNumber(n.Id, x);
            else { numbers.Remove(n); problems.Add($"{ById[n.Id].Name}: a number from 0 to 98, and only on a team"); }
        }
        for (bool again = numbers.Count > 0; again;)
        {
            again = false;
            foreach (var team in Final().Values)
                foreach (var g in team.GroupBy(m => m.Num).Where(g => g.Count() > 1))
                {
                    var mine = numbers.FirstOrDefault(n => g.Any(m => m.P.GameId == n.Id && (m.Moved || m.From == m.P.Team)));
                    if (mine.Num == null || again) continue;
                    problems.Add($"{ById[mine.Id].Name}: {g.First(m => m.P.GameId != mine.Id).Name} wears {mine.Num} too");
                    SetNumber(mine.Id, mine.Was);
                    numbers.Remove(mine);
                    again = true;
                }
        }
        done.UnionWith(numbers.Select(n => n.Id));
        foreach (var (id, want) in wants.Where(w => w.Value.Count > 0))
        {
            var bad = Put(id, want);
            if (bad.Count < want.Count) done.Add(id);
            problems.AddRange(bad.Select(b => ById[id].Name + ": " + b));
        }
        Changed();
        Say(done.Count == 0 ? "The file has nothing that differs from your roster." : $"{Num(done.Count, "player")} changed by the file. Save to game writes it.", problems.Count > 0 ? "caution" : "good");
        return new { players = done.Count, problems = problems.Take(200).ToArray(), more = Math.Max(0, problems.Count - 200) };
    }
}

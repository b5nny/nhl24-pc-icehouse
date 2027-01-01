// Weekly ratings: age, even limits up and down, and calmer goalies. ICEHOUSE's own calculation runs; its score gets the age step
// on the way in, and the overall it comes to is set again on the way out. Age step: fitted on 11 seasons, checked on the next.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using HarmonyLib;
using NHL27Kit.Core;

namespace IceHouseEngine;

static class Ratings
{
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
    const string Mark = "Rated with age and even limits";

    /// <summary>What a year of age is worth, in standard deviations of the score: younger than 25 gain, older than 28 lose.</summary>
    static readonly Dictionary<string, (double Young, double Old)> Year = new() { ["F"] = (.077, .033), ["D"] = (.070, .036) };

    static MethodInfo shift, fill;
    static DateTime day;
    static IList lines;          // the men being rated now; null once their score is seen
    static string role;
    static double[] worth;       // the overall their numbers are worth, among the game's own

    public static void Patch(Harmony harmony)
    {
        var t = typeof(WeeklyRatings);
        MethodInfo M(string n) => t.GetMethod(n, Any) ?? throw new MissingMethodException("WeeklyRatings", n);
        HarmonyMethod H(string n) => new(typeof(Ratings).GetMethod(n, Any));
        shift = M("ShiftTo"); fill = M("Fill");
        harmony.Patch(M("BuildAsync"), prefix: H(nameof(Today)));
        harmony.Patch(M("Mapped"), prefix: H(nameof(Age)), postfix: H(nameof(Worth)));
        harmony.Patch(M("Skaters"), prefix: H(nameof(SkatersFirst)), postfix: H(nameof(SkatersLast)));
        harmony.Patch(M("GoaliesAsync"), prefix: H(nameof(GoaliesFirst)), postfix: H(nameof(GoaliesLast)));
        harmony.Patch(M("Weeks"), postfix: H(nameof(SameFormula)));
        harmony.Patch(M("Apply"), postfix: H(nameof(SecondCopies)));
        foreach (var n in new[] { "Limit", "XFactorPass" }) harmony.Patch(M(n), prefix: H(nameof(Compare)), finalizer: H(nameof(Compared)));
    }

    static void Today(DateTime today) => day = today;

    // ---- a mod can have a team twice, with its players once more under other numbers (Center Ice 2026.12.22: Utah and Colorado)
    /// <summary>ICEHOUSE rates each man once. Whoever has his name, hand and month of birth and is not rated himself is him again, and gets
    /// the same numbers. Not the day: one of Center Ice's copies has another. X-Factors stay as they are.</summary>
    static void SecondCopies(T3Db __0, WeeklyResult __1)
    {
        if (__0.Table("exhibitionplayerbiotable") is not { } bio) return;
        T3Field F(T3Table t, string n) => t.Fields.FirstOrDefault(f => f.Name == n);
        var who = new[] { "firstname", "lastname", "handedness", "year", "month" }.Select(n => F(bio, n)).ToArray();
        if (who.Contains(null) || F(bio, "game_id") == null) return;
        var men = RosterHealth.Rows(__0, bio).Select(r => (Id: RosterHealth.Int(__0, bio, r, "game_id"),
            Who: string.Join('|', who.Select(f => Convert.ToString(__0.Get(bio, r, f))?.Trim().ToLowerInvariant())))).ToList();
        var rated = __1.Players.Where(p => p.Set is { Count: > 0 }).GroupBy(p => p.GameId).ToDictionary(g => g.Key, g => g.First());
        var all = __1.Players.Select(p => p.GameId).ToHashSet();
        var of = men.Where(m => rated.ContainsKey(m.Id)).GroupBy(m => m.Who).Where(g => g.Count() == 1).ToDictionary(g => g.Key, g => g.First().Id);
        var again = men.Where(m => !all.Contains(m.Id) && of.ContainsKey(m.Who)).GroupBy(m => m.Id).ToDictionary(g => g.Key, g => of[g.First().Who]);
        if (again.Count == 0) return;
        foreach (var name in new[] { "exhibitionskaterai", "exhibitiongoalieai" })
        {
            if (__0.Table(name) is not { } t) continue;
            var row = new Dictionary<int, int>();
            foreach (int r in RosterHealth.Rows(__0, t)) row[RosterHealth.Int(__0, t, r, "game_id")] = r;
            using (__0.Batch())
                foreach (var (copy, first) in again)
                    if (row.TryGetValue(copy, out int to) && row.TryGetValue(first, out int from))
                        foreach (var f in t.Fields)
                            if (rated[first].Set.ContainsKey(f.Name) && f.Name is not (['x', 's' or 'z', ..]) && !Equals(__0.Get(t, from, f), __0.Get(t, to, f))) __0.Set(t, to, f, __0.Get(t, from, f));
        }
    }

    // ---- the first list ICEHOUSE lays over the game's ratings is the score itself
    static bool seen;
    static void SkatersFirst(IList __1, string __2) { lines = __1; role = __2; worth = null; seen = false; }
    static void GoaliesFirst() { lines = null; role = "G"; worth = null; seen = false; }

    static void Age(ref double[] __0)
    {
        if (seen || role is null or "G" || lines == null || __0.Length != lines.Count) return;
        var (young, old) = Year[role];
        double mean = __0.Average(), sd = Math.Sqrt(__0.Average(x => (x - mean) * (x - mean)));
        __0 = __0.Select((x, i) =>
        {
            if (Api(lines[i]).Born is not { } born) return x;
            double age = Season(day) + 1 - born.Year;      // the year the season ends, as in the test
            return x + sd * Ahead(lines[i]) * (young * Math.Clamp(25 - age, 0, 6) - old * Math.Clamp(age - 28, 0, 10));
        }).ToArray();
    }

    static void Worth(double[] __result) { if (!seen && role != null) { seen = true; worth = __result; } }

    // ---- how old the numbers are: 1 = as in the test, a whole season between them and what they stand for. In midseason less.
    static int Season(DateTime d) => d.Month >= 9 ? d.Year : d.Year - 1;
    static double Ahead(object line)
    {
        double now = Games(line, "Now"), before = .3 * Games(line, "Before"), all = now + before;
        if (all <= 0) return 0;
        int y = Season(day);
        DateTime start = new(y, 10, 7), end = new(y + 1, 4, 16), until = day < start ? start : day > end ? end : day;
        double sinceNow = Math.Max(0, (day - start.AddDays((until - start).TotalDays / 2)).TotalDays) / 365, sinceBefore = Math.Max(0, (day - new DateTime(y, 1, 10)).TotalDays) / 365;
        return Math.Clamp((now * sinceNow + before * sinceBefore) / all / 1.23, 0, 1);
    }

    // ---- limits: falls are no longer slowed for men who play, and go down to 8 instead of 6. Further down was no more accurate and hit defensive players hardest.
    // A man who was hurt keeps his rating: a full fall takes 25 games this season (goalies 18).
    // Early in a season nobody has those yet: then two thirds of the most games anyone has played are enough
    static void SkatersLast(WeeklyResult __0, IList __1) => Again(__0, __1.Cast<object>().ToList(), n => n / (n + 6), 25, -8, 18);

    /// <summary>One season says little about a goalie (rank correlation with the next one: 0.16), so his rating moves about half as fast.</summary>
    static void GoaliesLast(WeeklyResult __0, IList __1, ref Task __result) => __result = After(__result, __0, __1);
    static async Task After(Task first, WeeklyResult week, IList all)
    {
        await first;
        var men = all.Cast<object>().Where(l => Games(l, "Now") + .3 * Games(l, "Before") + (double)Field(l, "AhlGames") >= 2).ToList();
        Again(week, men, n => .8 * n / (n + 25), 18, -8, 12);
    }

    static void Again(WeeklyResult week, List<object> men, Func<double, double> pull, double few, double down, double up)
    {
        var got = worth; var who = role; worth = null; role = null;
        if (got == null || men.Count == 0 || got.Length != men.Count || week.Players.Count < men.Count) { if (men.Count > 0) week.Notes.Add("Ratings of " + who + " left as ICEHOUSE works them out."); return; }
        few = Math.Min(few, .65 * men.Max(l => Games(l, "Now")));
        for (int i = 0; i < men.Count; i++)
        {
            var p = week.Players[week.Players.Count - men.Count + i]; var start = (Dictionary<string, double>)Field(men[i], "Base");
            if (p.NhlId != Api(men[i]).Id) throw new InvalidOperationException("The ratings are in another order than the players.");
            double ovr = start["skill_overall"], games = Games(men[i], "Now"), n = games + .3 * Games(men[i], "Before") + (who == "G" ? (double)Field(men[i], "AhlGames") : 0);
            int target = (int)Math.Round(ovr + Math.Clamp(pull(n) * (got[i] < ovr && few >= 1 ? Math.Min(1, games / few) : 1) * (got[i] - ovr), down, up));
            var now = p.Set.Where(x => start.ContainsKey(x.Key) && x.Key.StartsWith("c_") && x.Key != "c_overall").ToDictionary(x => x.Key, x => (double)x.Value);
            if (p.Overall != target) Fill(p, (Dictionary<string, double>)shift.Invoke(null, new object[] { now, now, who, target, new HashSet<string> { "c_faceoffs" }, 14.0 }));
            p.Model = p.Overall;
        }
        if (!week.Notes.Contains(Mark)) week.Notes.Add(Mark);
    }
    static void Fill(WeeklyPlayer p, Dictionary<string, double> set) => fill.Invoke(null, new object[] { p, set });

    /// <summary>Weeks worked out by the old formula don't count as "last week": in steps of 1 the new one would take months to arrive.
    /// So its first week starts from the game's ratings, as ICEHOUSE's first week does.</summary>
    static bool comparing;
    static void Compare() => comparing = true;
    static void Compared() => comparing = false;
    static void SameFormula(ref List<WeeklyResult> __result)
    {
        var mine = __result.Where(w => w.Notes.Contains(Mark)).ToList();
        if (comparing || mine.Count > 0) __result = mine;
    }

    static object Field(object line, string name) => line.GetType().GetField(name, Any).GetValue(line);
    static NhlPlayer Api(object line) => (NhlPlayer)Field(line, "Api");
    static double Games(object line, string year) => (Field(line, year) as Dictionary<string, double>)?.GetValueOrDefault("games_played") ?? 0;
}

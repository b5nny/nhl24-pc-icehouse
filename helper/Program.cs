// ICEHOUSE's roster tools, driven by the launcher over stdin and stdout, one JSON message per line.
//   in:  {"id": 1, "call": "roster_apply", "args": [...]}
//   out: {"id": 1, "result": ...} or {"id": 1, "error": "..."}, and {"seq": n, "slices": {...}, "log": {...}} when something changed
// It runs the Host class of ICEHOUSE's own launcher the way that launcher's self-test does: without a window. Everything
// that reads or writes rosters is ICEHOUSE's code. Those members are private, so the build is tied to one version of it.
using System;
using System.Collections;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Threading;
using NHL27Kit.Companion;
using NHL27Kit.Core;
using NHL27Kit.Launcher;
using NHL27Kit.Launcher.Web;

namespace IceHouseEngine;

static class Program
{
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly string[] Parts = { "status", "question", "rail", "roster", "roster_card", "lines", "save", "ratings", "updates" };
    // Only these: starting the game, folders, engine settings and ICEHOUSE's own updater belong to the launcher.
    static readonly HashSet<string> Allowed = new()
    {
        "tab", "answer", "rail_team", "rail_league", "rail_step", "roster_search", "roster_player", "roster_keep", "roster_apply", "roster_undo",
        "roster_move", "roster_move_cancel", "edits_open", "edit_remove", "drop_edits", "save", "undo_saves",
        "lines_section", "lines_slot", "set_slot", "set_captain", "auto_group", "lines_real", "lines_apply", "lines_undo",
        "ratings_build", "ratings_apply", "ratings_undo", "ratings_xf", "ratings_xcap", "ratings_pick", "ratings_search", "update_check", "update_apply", "set",
        "trade", "trade_teams", "trade_list", "check", "mine_forget", "mine_keep", "mine_put_back", "sheet_out", "sheet_in", "xfactors", "served",
    };
    static readonly HashSet<string> Settings = new() { "rt_max_ovr", "rt_max_attr", "rt_calibrate", "up_real", "up_lines" };
    static readonly ConcurrentDictionary<string, bool> Touched = new();
    static TextWriter _out;
    static Host _host;
    static Extras _extras;
    static long _seq;
    static int _logged, _calls;
    static object _status, _question;
    static bool _loaded, _wasWriting;

    /// <summary>Host notes what changed in a set and may clear it before we look; hashing the name is where we hear of it.</summary>
    sealed class Listener : IEqualityComparer<string>
    {
        public bool Equals(string a, string b) => a == b;
        public int GetHashCode(string s) { Touched[s] = true; return s.GetHashCode(); }
    }

    static FieldInfo F(string name) => typeof(Host).GetField(name, Any) ?? throw new MissingFieldException("Host", name);
    static MethodInfo M(string name, params Type[] args) => (args.Length > 0 ? typeof(Host).GetMethod(name, Any, args) : typeof(Host).GetMethod(name, Any)) ?? throw new MissingMethodException("Host", name);
    static object Get(string name) => F(name).GetValue(_host);

    static void Send(object message)
    {
        _out.WriteLine(JsonSerializer.Serialize(message, Host.JsonOut));
        _out.Flush();
    }

    static string Arg(string[] a, string name)
    {
        int i = Array.IndexOf(a, name);
        return i >= 0 && i + 1 < a.Length ? a[i + 1] : null;
    }

    [STAThread]
    static int Main(string[] args)
    {
        _out = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
        try { Start(args); }
        catch (Exception e)
        {
            Send(new { fatal = (e is TargetInvocationException { InnerException: { } inner } ? inner : e).Message });
            return 1;
        }
        Dispatcher.Run();
        return 0;
    }

    static void Start(string[] args)
    {
        string home = Path.GetFullPath(Arg(args, "--home")), data = Path.GetFullPath(Arg(args, "--data"));
        Directory.CreateDirectory(data);
        CompanionConfig.Folder = data;
        RunHistory.Folder = data;
        Environment.SetEnvironmentVariable("NHL27KIT_ROOT", data);
        var s = File.Exists(LauncherSettings.File_) ? JsonSerializer.Deserialize<LauncherSettings>(File.ReadAllText(LauncherSettings.File_))
            : new LauncherSettings { RealLines = true, RebuildLines = true };
        s.Install = home;
        s.CheckAppOnStart = s.CheckRostersOnStart = false;
        s.Ratings.AutoWeekly = false;
        s.Ratings.TestRoot = Path.GetDirectoryName(home.TrimEnd('\\')) ?? home;     // ICEHOUSE's guard: it writes under this folder only
        s.Ratings.OodleDll = Arg(args, "--oodle") ?? "";

        Fixes.Apply();
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        var make = typeof(Host).GetConstructor(Any, new[] { typeof(WebWindow), typeof(LauncherSettings) }) ?? throw new MissingMethodException("Host", ".ctor");
        var window = typeof(WebWindow).GetConstructor(Any, new[] { typeof(Func<WebWindow, Host>) }) ?? throw new MissingMethodException("WebWindow", ".ctor");
        window.Invoke(new object[] { (Func<WebWindow, Host>)(w => _host = (Host)make.Invoke(new object[] { w, s })) });
        F("_dirty").SetValue(_host, new HashSet<string>(new Listener()));
        foreach (var name in new[] { "_status", "_question", "_log", "_writing", "_loading", "_db" }) F(name);
        _extras = new Extras(_host, data, name => Touched[name] = true);
        M("EnsureRoster"); M("Slices", typeof(IEnumerable<string>)); M("GameRunning");

        Send(new { ready = true });
        M("EnsureRoster").Invoke(_host, null);
        foreach (var p in Parts) Touched[p] = true;
        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(100) };
        timer.Tick += (_, _) => Push();
        timer.Start();
        var ui = Dispatcher.CurrentDispatcher;
        new Thread(() => Read(ui)) { IsBackground = true }.Start();
    }

    static void Read(Dispatcher ui)
    {
        using var input = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
        while (input.ReadLine() is { } line)
            if (line.Length > 0) ui.BeginInvoke(() => _ = Answer(line));
        // The launcher is gone. A write that has begun is finished first: half of one would break the game's files.
        ui.BeginInvoke(() =>
        {
            var wait = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(200) };
            wait.Tick += (_, _) => { if (!(bool)Get("_writing")) ui.InvokeShutdown(); };
            wait.Start();
        });
    }

    static object[] SayArgs(string text) =>
        M("Say").GetParameters().Select((p, i) => i == 0 ? text : i == 1 ? "bad" : p.HasDefaultValue ? p.DefaultValue : null).ToArray();

    /// <summary>Our own calls, and ICEHOUSE's with ours around them.</summary>
    static async Task<object> Do(string name, JsonElement[] a)
    {
        switch (name)
        {
            case "save": await _extras.Save(a); return null;
            case "ratings_build": await _extras.Under(() => Theirs(name, a)); return null;      // a week keeps the X-Factors it saw first, for good
            case "update_apply" or "ratings_apply": await _extras.Under(() => _extras.Around(() => Theirs(name, a))); return null;
            case "undo_saves" or "ratings_undo": await _extras.XBackForGood(); var before = Get("_status"); Originals.Undoing = true; try { await Theirs(name, a); } finally { Originals.Undoing = false; } if (!ReferenceEquals(before, Get("_status"))) _extras.Forget(); return null;
            case "trade": return _extras.Trade(a[0].EnumerateArray().Select(s => new Extras.Step(s[0].GetInt32(), s[1].GetInt32(), s[2].ValueKind == JsonValueKind.Number ? s[2].GetInt32() : -1)).ToList());
            case "trade_teams": return _extras.TradeTeams();
            case "trade_list": return _extras.TradeList(a[0].GetInt32());
            case "check": return _extras.CheckNow();
            case "mine_forget": _extras.ForgetOne(a[0].GetString()); return null;
            case "mine_keep": _extras.Keep(a[0].GetBoolean()); return null;
            case "mine_put_back": await _extras.Under(_extras.Restore); return null;
            case "xfactors": await _extras.SetX(a[0].GetBoolean()); return null;
            case "served": await _extras.Under(() => _extras.Served(a[0])); return null;
            case "sheet_out": return _extras.SheetOut(a[0].GetString());
            case "sheet_in": return await _extras.SheetIn(a[0]);
            default: return await Theirs(name, a);
        }
    }

    static async Task<object> Theirs(string name, JsonElement[] args)
    {
        object result = await _host.Call(name, args);
        if (result is not Task inner) return result;        // some calls hand back the task itself
        await inner;
        result = inner.GetType().GetProperty("Result")?.GetValue(inner);
        return result?.GetType().Name == "VoidTaskResult" ? null : result;
    }

    static async Task Answer(string line)
    {
        int id = 0;
        string name = null;
        _calls++;
        try
        {
            using var doc = JsonDocument.Parse(line);
            var m = doc.RootElement.Clone();
            id = m.GetProperty("id").GetInt32();
            name = m.GetProperty("call").GetString();
            var args = m.TryGetProperty("args", out var a) ? a.EnumerateArray().ToArray() : Array.Empty<JsonElement>();
            if (name == "ready") { foreach (var p in Parts) Touched[p] = true; Push(); Send(new { id, result = true }); return; }
            if (!Allowed.Contains(name)) throw new InvalidOperationException("no call " + name);
            if (name == "set" && !Settings.Contains(args[0].GetString())) throw new InvalidOperationException("no setting " + args[0]);
            Send(new { id, result = await Do(name, args) });
        }
        catch (Exception e)
        {
            Console.Error.WriteLine(e);
            if (name is "save" or "undo_saves" or "ratings_apply" or "ratings_undo" or "update_apply" or "mine_put_back" or "xfactors" or "served")
                M("Say").Invoke(_host, SayArgs("That did not finish: " + e.Message + " Press Put back the game's roster before you play."));
            Send(new { id, error = e.Message });
        }
        finally { _calls--; foreach (var p in Parts) if (p is "status" or "save" or "question") Touched[p] = true; }
    }

    /// <summary>Reading the roster leaves about 2 GB of used memory behind, which Windows only gets back when asked.</summary>
    static void Tidy() => Task.Run(() =>
    {
        System.Runtime.GCSettings.LargeObjectHeapCompactionMode = System.Runtime.GCLargeObjectHeapCompactionMode.CompactOnce;
        GC.Collect(2, GCCollectionMode.Aggressive, true, true);
    });

    static void Push()
    {
        object status = Get("_status"), question = Get("_question");
        bool writing = (bool)Get("_writing"), loaded = Get("_db") != null;
        if (!ReferenceEquals(status, _status)) { _status = status; Touched["status"] = true; }
        if (!ReferenceEquals(question, _question)) { _question = question; Touched["question"] = true; }
        if (loaded != _loaded || writing != _wasWriting) { if (loaded != _loaded || !writing) Tidy(); _loaded = loaded; _wasWriting = writing; foreach (var p in Parts) Touched[p] = true; }
        var names = Parts.Where(p => Touched.TryRemove(p, out _)).ToArray();
        var log = (IList)Get("_log");
        if (log.Count < _logged) _logged = Math.Max(0, log.Count - 1);
        var lines = log.Cast<string>().Skip(_logged).ToArray();
        _logged = log.Count;
        bool mine = Touched.TryRemove("mine", out _) || names.Contains("save");
        if (names.Length == 0 && lines.Length == 0 && !mine) return;
        var slices = (Dictionary<string, object>)M("Slices", typeof(IEnumerable<string>)).Invoke(_host, new object[] { names });
        if (mine && !writing) slices["mine"] = _extras.Slice();
        Send(new { seq = ++_seq, slices, writing, log = new { lines, clear = false } });
    }
}

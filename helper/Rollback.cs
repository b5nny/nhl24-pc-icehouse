// A save writes the five roster files one after another. When one of them can't be written, ICEHOUSE stops there and the ones before it
// stay changed: half a trade is in the game. Here everything a save touches is noted first, and put back when the save fails.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using HarmonyLib;
using NHL27Kit.Core;
using NHL27Kit.Launcher.Web;

namespace IceHouseEngine;

static class Rollback
{
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
    const string Kept = ".kept";

    sealed record Piece(string Path, long Offset, byte[] Bytes, long Length);      // Length: the whole file then, -1 for "leave it", -2: there was no file

    sealed class Run
    {
        public string Dir;
        public readonly Dictionary<string, byte[]> Lists = new();
        public readonly List<Piece> Pieces = new();
        public readonly HashSet<string> Seen = new(StringComparer.OrdinalIgnoreCase);
        public readonly List<string> Moved = new();
        public HashSet<string> Before;
    }

    static Run _run;

    public static void Patch(Harmony harmony)
    {
        MethodInfo Of(Type type, string name) => type.GetMethod(name, Any) ?? throw new MissingMethodException(type.Name, name);
        HarmonyMethod Mine(string name) => new(typeof(Rollback).GetMethod(name, Any));
        harmony.Patch(Of(typeof(Host), "WriteRosterDbs"), prefix: Mine(nameof(Begin)), finalizer: Mine(nameof(End)));
        harmony.Patch(Of(typeof(ModStore), "Write"), prefix: Mine(nameof(Note)));
        harmony.Patch(Of(typeof(ModStore), "Remove"), prefix: Mine(nameof(Keep)));
    }

    static void Begin(Host __instance)
    {
        string dir = (string)(typeof(Host).GetProperty("Store", Any) ?? throw new MissingMemberException("Host", "Store")).GetValue(__instance);
        var run = new Run { Dir = dir };
        if (Directory.Exists(dir))
            foreach (var d in Directory.GetDirectories(dir, "*" + Kept)) Directory.Delete(d, true);         // the PC went off during a save
        foreach (var name in new[] { "mods.json", "leftovers.json" })
        {
            string path = Path.Combine(dir, name);
            run.Lists[path] = File.Exists(path) ? File.ReadAllBytes(path) : null;
        }
        run.Before = Directory.Exists(dir) ? Directory.GetDirectories(dir).ToHashSet(StringComparer.OrdinalIgnoreCase) : new();
        _run = run;
    }

    /// <summary>Every change of a game file goes through here, both a save and the undo of an earlier one.</summary>
    static void Note(ModStore __instance, ModEntry __0, string __1)
    {
        if (_run is not { } run) return;
        foreach (var p in __0.Patches)
        {
            string path = Path.GetFullPath(Path.Combine(__1, p.File.Replace('/', Path.DirectorySeparatorChar)));
            if (run.Seen.Add(path))
            {
                if (!File.Exists(path)) { run.Pieces.Add(new(path, 0, null, -2)); continue; }
                long length = new FileInfo(path).Length;
                // a large file: only its end can get shorter, and that is what earlier saves added
                long from = length <= Originals.Small ? 0 : Math.Min(length, Originals.LengthOf(__instance, p.File) ?? length);
                run.Pieces.Add(new(path, from, Bytes(path, from, length - from), length));
            }
            if (!p.Append && !p.NewFile && File.Exists(path) && new FileInfo(path).Length > Originals.Small && run.Seen.Add(path + "|" + p.Offset))
                run.Pieces.Add(new(path, p.Offset, Bytes(path, p.Offset, p.Length), -1));
        }
    }

    static byte[] Bytes(string path, long from, long count)
    {
        using var f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
        f.Position = from;
        var all = new byte[Math.Max(0, Math.Min(count, f.Length - from))];
        f.ReadExactly(all);
        return all;
    }

    /// <summary>ICEHOUSE deletes the bytes of a save that a new one replaces. Until the new one is done they are only set aside.</summary>
    static void Keep(ModStore __instance, ModEntry __0)
    {
        string dir = Path.Combine(__instance.Dir, __0.Id);
        if (_run is not { } run || !run.Before.Contains(dir) || !Directory.Exists(dir)) return;
        Directory.Move(dir, dir + Kept);
        run.Moved.Add(dir);
    }

    static Exception End(Exception __exception)
    {
        if (_run is not { } run) return __exception;
        _run = null;
        if (__exception == null)
        {
            if (KeepNext) KeepRun(run);
            foreach (var dir in run.Moved.Where(d => Directory.Exists(d + Kept)))
                try { Directory.Delete(dir + Kept, true); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
            return null;
        }
        Console.Error.WriteLine("save failed, putting everything back: " + __exception);
        try
        {
            foreach (var p in Enumerable.Reverse(run.Pieces))
            {
                if (p.Length == -2) { File.Delete(p.Path); continue; }
                FileLinks.Break(p.Path);
                using var f = new FileStream(p.Path, FileMode.Open, FileAccess.Write, FileShare.Read);
                f.Position = p.Offset;
                f.Write(p.Bytes);
                if (p.Length >= 0) f.SetLength(p.Length);
                f.Flush(true);
            }
            foreach (var dir in run.Moved) Directory.Move(dir + Kept, dir);
            foreach (var (path, was) in run.Lists)
                if (was == null) File.Delete(path); else File.WriteAllBytes(path, was);
            foreach (var dir in Directory.Exists(run.Dir) ? Directory.GetDirectories(run.Dir) : Array.Empty<string>())
                if (!run.Before.Contains(dir) && Path.GetFileName(dir) is not ("original" or "xfactors")) Directory.Delete(dir, true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            Console.Error.WriteLine("putting back failed: " + e);
            return new InvalidOperationException($"{Reason(__exception)} Part of it is in the game now. Press Put back the game's roster before you play.");
        }
        return new InvalidOperationException($"{Reason(__exception)} Nothing in your game was changed.");
    }

    // ---- one save whose way back is kept on the drive (X-Factors off, XFactors.cs)
    public static bool KeepNext;

    public sealed class Part
    {
        public string Path { get; set; }                     // seen from the folder with the list of saves, so the game can be moved
        public long Offset { get; set; }
        public long Length { get; set; }                     // as in Piece
        public string Bytes { get; set; }                    // the file with what was there; null: there was no file
        public long NowLength { get; set; }                  // how the save left it
        public string Now { get; set; }
    }

    public sealed class Way
    {
        public List<Part> Parts { get; set; } = new();
        public Dictionary<string, bool> Lists { get; set; } = new();     // name: it was there
        public List<string> Before { get; set; } = new();
    }

    static string KeptIn(string store) => Path.Combine(store, "xfactors");
    static string WayFile(string store) => Path.Combine(KeptIn(store), "way.json");
    public static bool IsKept(string store) => File.Exists(WayFile(store));
    static string Sum(byte[] b) => Convert.ToHexString(SHA256.HashData(b));

    static void KeepRun(Run run)
    {
        string to = KeptIn(run.Dir);
        if (Directory.Exists(to)) Directory.Delete(to, true);
        Directory.CreateDirectory(to);
        var way = new Way { Before = run.Before.Select(Path.GetFileName).ToList() };
        foreach (var p in run.Pieces)
        {
            var part = new Part { Path = Path.GetRelativePath(run.Dir, p.Path), Offset = p.Offset, Length = p.Length, NowLength = File.Exists(p.Path) ? new FileInfo(p.Path).Length : -1 };
            if (p.Bytes != null) File.WriteAllBytes(Path.Combine(to, part.Bytes = way.Parts.Count + ".bin"), p.Bytes);
            part.Now = part.NowLength < 0 ? "" : Sum(Bytes(p.Path, p.Offset, p.Length == -1 ? p.Bytes.Length : part.NowLength - p.Offset));
            way.Parts.Add(part);
        }
        foreach (var (path, was) in run.Lists)
        {
            way.Lists[Path.GetFileName(path)] = was != null;
            if (was != null) File.WriteAllBytes(Path.Combine(to, Path.GetFileName(path)), was);
        }
        foreach (var dir in run.Moved) Directory.Move(dir + Kept, Path.Combine(to, "dir-" + Path.GetFileName(dir)));
        File.WriteAllText(WayFile(run.Dir) + ".new", JsonSerializer.Serialize(way));
        File.Move(WayFile(run.Dir) + ".new", WayFile(run.Dir), true);           // from here on it counts
    }

    /// <summary>Every byte of that save goes back. Nothing is touched when a file is neither as the save left it nor as it was before.</summary>
    public static void PutKeptBack(string store)
    {
        string from = KeptIn(store);
        var way = JsonSerializer.Deserialize<Way>(File.ReadAllText(WayFile(store)));
        string At(Part p) => Path.GetFullPath(Path.Combine(store, p.Path));
        byte[] Was(Part p) => p.Bytes == null ? null : File.ReadAllBytes(Path.Combine(from, p.Bytes));
        foreach (var p in way.Parts)
        {
            long now = File.Exists(At(p)) ? new FileInfo(At(p)).Length : -1;
            var was = Was(p);
            bool Same(long length, string sum) => p.Length == -1 ? now >= p.Offset + was.Length && Sum(Bytes(At(p), p.Offset, was.Length)) == sum
                : now == length && (now < 0 || Sum(Bytes(At(p), p.Offset, now - p.Offset)) == sum);
            if (!Same(p.NowLength, p.Now) && !Same(p.Length == -2 ? -1 : p.Length, was == null ? "" : Sum(was)))
                throw new InvalidOperationException("Something else changed the game's roster files since X-Factors were turned off. Press Put back the game's roster.");
        }
        foreach (var p in Enumerable.Reverse(way.Parts))
        {
            if (p.Length == -2) { File.Delete(At(p)); continue; }
            FileLinks.Break(At(p));
            using var f = new FileStream(At(p), FileMode.Open, FileAccess.Write, FileShare.Read);
            f.Position = p.Offset;
            f.Write(Was(p));
            if (p.Length >= 0) f.SetLength(p.Length);
            f.Flush(true);
        }
        foreach (var dir in Directory.GetDirectories(from, "dir-*"))
        {
            string to = Path.Combine(store, Path.GetFileName(dir)[4..]);
            if (Directory.Exists(to)) Directory.Delete(to, true);
            Directory.Move(dir, to);
        }
        foreach (var (name, there) in way.Lists)
            if (there) File.Copy(Path.Combine(from, name), Path.Combine(store, name), true); else File.Delete(Path.Combine(store, name));
        foreach (var dir in Directory.GetDirectories(store))
            if (!way.Before.Contains(Path.GetFileName(dir), StringComparer.OrdinalIgnoreCase) && Path.GetFileName(dir) is not ("original" or "xfactors")) Directory.Delete(dir, true);
        File.Delete(WayFile(store));
        Directory.Delete(from, true);
    }

    static string Reason(Exception e) => e.Message.Replace(" Press Put back the game's roster before you play.", "").TrimEnd('.', ' ') + ".";
}

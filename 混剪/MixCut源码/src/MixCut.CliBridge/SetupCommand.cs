using System.Text.Json;
using System.Text.Json.Nodes;
using System.IO;

internal static class SetupCommand
{
    static readonly string[] Keys = ["workspace", "media_library", "archive", "models", "data_root", "studio_python", "paddle_ocr", "fonts", "ffmpeg", "ffprobe", "voice_registry", "voice_root", "cosyvoice_cli", "bgm", "output"];
    internal static int Run(string[] args)
    {
        try {
            var file = Environment.GetEnvironmentVariable("MIXCUT_PATHS_FILE") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MixCut", "paths.json");
            var data = File.Exists(file) ? JsonNode.Parse(File.ReadAllText(file))?.AsObject() ?? throw new InvalidDataException("Invalid path settings") : new JsonObject();
            var op = args.Length > 1 ? args[1] : "check";
            if (op == "set") {
                if (args.Length != 4 || !Keys.Contains(args[2]) || !Path.IsPathFullyQualified(args[3])) throw new ArgumentException("Usage: --setup set KEY ABSOLUTE_PATH");
                data[args[2]] = Path.GetFullPath(args[3]); Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(file))!);
                var tmp = file + ".tmp"; File.WriteAllText(tmp, data.ToJsonString(new JsonSerializerOptions { WriteIndented = true })); File.Move(tmp, file, true);
            } else if (op is not ("check" or "list")) throw new ArgumentException("Usage: --setup check|list|set KEY ABSOLUTE_PATH");
            var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            var defaults = new Dictionary<string,string> { ["workspace"]=Path.Combine(home,"MixCut","workspace"), ["media_library"]=Path.Combine(home,"MixCut","media"), ["archive"]=Path.Combine(home,"MixCut","archive"), ["models"]=Path.Combine(home,"MixCut","models"), ["data_root"]=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),"MixCut") };
            var env = new Dictionary<string,string> { ["workspace"]="MIXCUT_MATRIX_WORKSPACE", ["media_library"]="MIXCUT_MEDIA_LIBRARY", ["archive"]="MIXCUT_CONTENT_ORIGINAL_ARCHIVE", ["data_root"]="MIXCUT_DATA_ROOT" };
            var workspace = Environment.GetEnvironmentVariable("MIXCUT_MATRIX_WORKSPACE") ?? data["workspace"]?.GetValue<string>() ?? defaults["workspace"];
            var media = Environment.GetEnvironmentVariable("MIXCUT_MEDIA_LIBRARY") ?? data["media_library"]?.GetValue<string>() ?? defaults["media_library"];
            defaults["studio_python"] = Path.Combine(workspace,"万物荟","WWHP","tools","studio-python","python.exe");
            defaults["paddle_ocr"] = Path.Combine(workspace,"PaddleOCR-thirdparty");
            defaults["fonts"] = Path.Combine(workspace,"WHFactory","runtime","fonts");
            var bundledBinaries = Path.Combine(AppContext.BaseDirectory, "bin");
            var binaries = Environment.GetEnvironmentVariable("MIXCUT_CONTENT_BIN")
                ?? (File.Exists(Path.Combine(bundledBinaries, "ffmpeg.exe")) ? bundledBinaries : Path.Combine(workspace,"矩阵制片","程序","MixCut","bin"));
            defaults["ffmpeg"] = Path.Combine(binaries, "ffmpeg.exe");
            defaults["ffprobe"] = Path.Combine(binaries, "ffprobe.exe");
            defaults["voice_registry"] = Path.Combine(workspace,"万物荟","WWHP","voices","音色登记.json");
            defaults["voice_root"] = Path.Combine(workspace,"万物荟","WWHP");
            defaults["cosyvoice_cli"] = Path.Combine(data["voice_root"]?.GetValue<string>() ?? defaults["voice_root"],"tools","q8","runtime","cosyvoice-cli.exe");
            defaults["bgm"] = Path.Combine(media,"配乐","bgm");
            var dataRoot = Environment.GetEnvironmentVariable("MIXCUT_DATA_ROOT") ?? data["data_root"]?.GetValue<string>() ?? defaults["data_root"];
            defaults["output"] = File.Exists(Path.Combine(workspace, "矩阵制片", "content", "studio.py"))
                ? Path.Combine(workspace, "矩阵制片", "内容生产数据", "整篇成片")
                : Path.Combine(dataRoot, "内容生产数据", "整篇成片");
            var paths = Keys.ToDictionary(k => k, k => (env.TryGetValue(k,out var name) ? Environment.GetEnvironmentVariable(name) : null) ?? data[k]?.GetValue<string>() ?? defaults[k]);
            var checks = paths.ToDictionary(x => x.Key, x => new[] { "studio_python", "ffmpeg", "ffprobe", "voice_registry", "cosyvoice_cli" }.Contains(x.Key) ? File.Exists(x.Value) : Directory.Exists(x.Value));
            var python = paths["studio_python"];
            Console.WriteLine(JsonSerializer.Serialize(new { settings_file=file, paths, exists=checks, python, python_exists=File.Exists(python) }));
            return 0;
        } catch (Exception e) { Console.WriteLine(JsonSerializer.Serialize(new { error=e.Message })); return 1; }
    }
}

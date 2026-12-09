using Microsoft.Win32;
using System.IO;

namespace MixCut.Infrastructure;

/// <summary>当前 Windows 用户可选的登录启动；只有用户点击设置时才修改。</summary>
public interface IStartupEntryStore
{
    string? Read();
    void Write(string command);
    void Remove();
}

public sealed class WindowsStartupEntryStore : IStartupEntryStore
{
    private const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string Name = "MixCut";
    public string? Read()
    {
        using var key = Registry.CurrentUser.OpenSubKey(RunKey, writable: false);
        return key?.GetValue(Name) as string;
    }
    public void Write(string command)
    {
        using var key = Registry.CurrentUser.CreateSubKey(RunKey, writable: true)
            ?? throw new InvalidOperationException("无法打开当前用户的开机启动设置。");
        key.SetValue(Name, command, RegistryValueKind.String);
    }
    public void Remove()
    {
        using var key = Registry.CurrentUser.OpenSubKey(RunKey, writable: true);
        key?.DeleteValue(Name, throwOnMissingValue: false);
    }
}

public sealed class StartupRegistration(IStartupEntryStore store)
{
    public const string TrayArgument = "--start-minimized";
    public bool IsEnabled => !string.IsNullOrWhiteSpace(store.Read());
    public static string CommandFor(string executable)
    {
        if (string.IsNullOrWhiteSpace(executable) || !Path.IsPathFullyQualified(executable)
            || !string.Equals(Path.GetFileName(executable), "MixCut.exe", StringComparison.OrdinalIgnoreCase)
            || executable.Contains('"'))
            throw new InvalidOperationException("请从 MixCut.exe 启动后再设置开机启动。");
        return $"\"{executable}\" {TrayArgument}";
    }
    public void SetEnabled(bool enabled, string executable)
    {
        if (enabled) store.Write(CommandFor(executable));
        else store.Remove();
    }
}

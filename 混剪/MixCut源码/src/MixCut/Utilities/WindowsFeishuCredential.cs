using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;

namespace MixCut.Utilities;

internal sealed class WindowsFeishuCredential
{
    private const int Generic = 1;
    private const int PersistOnThisComputer = 2;
    private const int NotFound = 1168;
    private readonly string _target;
    private readonly FeishuSecretStore _legacy;

    internal WindowsFeishuCredential(string root)
    {
        var path = Path.TrimEndingDirectorySeparator(Path.GetFullPath(root)).ToUpperInvariant();
        _target = "MixCut/Feishu/" + Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(path)));
        _legacy = new FeishuSecretStore(Path.Combine(root, "feishu-review.secret"));
    }

    internal bool Exists
    {
        get
        {
            if (!TryRead(out var credential)) return _legacy.Exists;
            CredFree(credential);
            return true;
        }
    }

    internal string? Read()
    {
        if (!TryRead(out var pointer))
        {
            var previous = _legacy.Read();
            if (!string.IsNullOrWhiteSpace(previous)) Save(previous);
            return previous;
        }
        try
        {
            var credential = Marshal.PtrToStructure<Credential>(pointer);
            return Marshal.PtrToStringUni(credential.Blob, credential.BlobSize / sizeof(char));
        }
        finally { CredFree(pointer); }
    }

    internal void Save(string secret)
    {
        var value = secret.Trim();
        if (value.Length == 0) throw new ArgumentException("请填写飞书 App Secret。");
        var buffer = Marshal.StringToCoTaskMemUni(value);
        try
        {
            var credential = new Credential
            {
                Type = Generic, Target = _target, BlobSize = value.Length * sizeof(char),
                Blob = buffer, Persist = PersistOnThisComputer
            };
            if (!CredWrite(ref credential, 0)) throw CredentialError();
            _legacy.Remove();
        }
        finally { Marshal.ZeroFreeCoTaskMemUnicode(buffer); }
    }

    internal void Remove()
    {
        _legacy.Remove();
        if (!CredDelete(_target, Generic, 0) && Marshal.GetLastWin32Error() != NotFound)
            throw CredentialError();
    }

    private bool TryRead(out IntPtr pointer)
    {
        if (CredRead(_target, Generic, 0, out pointer)) return true;
        if (Marshal.GetLastWin32Error() == NotFound) return false;
        throw CredentialError();
    }

    private static InvalidOperationException CredentialError() =>
        new("无法访问 Windows 凭据管理器。", new Win32Exception(Marshal.GetLastWin32Error()));

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct Credential
    {
        public int Flags, Type;
        public string Target;
        public string? Comment;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastWritten;
        public int BlobSize;
        public IntPtr Blob;
        public int Persist, AttributeCount;
        public IntPtr Attributes;
        public string? TargetAlias, UserName;
    }

    [DllImport("advapi32.dll", EntryPoint = "CredReadW", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredRead(string target, int type, int flags, out IntPtr credential);

    [DllImport("advapi32.dll", EntryPoint = "CredWriteW", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredWrite(ref Credential credential, int flags);

    [DllImport("advapi32.dll", EntryPoint = "CredDeleteW", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CredDelete(string target, int type, int flags);

    [DllImport("advapi32.dll")]
    private static extern void CredFree(IntPtr credential);
}

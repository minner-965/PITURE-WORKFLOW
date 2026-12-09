using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace MixCut.Utilities;

/// <summary>跨桌面与 CLI 共享，只有当前 Windows 用户可解密。</summary>
public sealed class FeishuSecretStore(string path)
{
    public bool Exists => File.Exists(path);
    public void Save(string secret)
    {
        if (string.IsNullOrWhiteSpace(secret)) throw new ArgumentException("请填写飞书 App Secret。");
        var encrypted=ProtectedData.Protect(Encoding.UTF8.GetBytes(secret.Trim()),null,DataProtectionScope.CurrentUser);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var tmp=path+"."+Guid.NewGuid().ToString("N")+".tmp";
        try { File.WriteAllBytes(tmp,encrypted);File.Move(tmp,path,true); }
        finally { if(File.Exists(tmp))File.Delete(tmp); }
    }
    public string? Read() => !File.Exists(path) ? null : Encoding.UTF8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(path),null,DataProtectionScope.CurrentUser));
    public void Remove() { if(File.Exists(path))File.Delete(path); }
}

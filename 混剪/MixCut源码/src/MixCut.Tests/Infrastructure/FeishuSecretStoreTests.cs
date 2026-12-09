using System.IO;
using System.Text;
using MixCut.Utilities;
using Xunit;

namespace MixCut.Tests.Infrastructure;
public sealed class FeishuSecretStoreTests
{
    [Fact]
    public void WindowsCredentialMigratesTheLegacyValueAndKeepsItOutOfTheDataDirectory()
    {
        var root = Path.Combine(Path.GetTempPath(), "mixcut-wincred-" + Guid.NewGuid().ToString("N"));
        var legacy = new FeishuSecretStore(Path.Combine(root, "feishu-review.secret"));
        var credentials = new WindowsFeishuCredential(root);
        try
        {
            Assert.False(credentials.Exists);
            var sentinel = Guid.NewGuid().ToString("N") + "密钥测试";
            legacy.Save(sentinel);
            Assert.Equal(sentinel, credentials.Read());
            Assert.False(legacy.Exists);
            Assert.Equal(sentinel, new WindowsFeishuCredential(root).Read());
            credentials.Remove();
            Assert.False(credentials.Exists);
            Assert.Null(credentials.Read());
        }
        finally
        {
            credentials.Remove();
            if (Directory.Exists(root)) Directory.Delete(root);
        }
    }

    [Fact]
    public void TemporarySecretIsEncryptedAndSharedAcrossInstances()
    {
        var root=Path.Combine(Path.GetTempPath(),"mixcut-feishu-test-"+Guid.NewGuid().ToString("N"));
        var file=Path.Combine(root,"secret.bin");
        try
        {
            var a=new FeishuSecretStore(file);var b=new FeishuSecretStore(file);
            Assert.False(a.Exists);Assert.Null(b.Read());
            const string value="fake-test-secret-密码-not-real";
            a.Save(value);Assert.Equal(value,b.Read());
            Assert.DoesNotContain(value,Encoding.UTF8.GetString(File.ReadAllBytes(file)));
            b.Save("fake-replacement");Assert.Equal("fake-replacement",a.Read());
            a.Remove();Assert.False(b.Exists);Assert.Null(b.Read());
        }
        finally { if(Directory.Exists(root))Directory.Delete(root,true); }
    }
    [Fact]
    public void RefusesEmptySecret()
    {
        var file=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N"));
        Assert.Throws<ArgumentException>(()=>new FeishuSecretStore(file).Save("  "));
        Assert.False(File.Exists(file));
    }
}

#!/usr/bin/env python3
"""把本机当前的项目文件夹和仓库逐文件对比（只读，不改任何文件）。

用法（在仓库根目录，本机 PowerShell）：
    python tools\\compare_local.py --source F:\\codex --animateswap D:\\AnimateSwap

输出到仓库根目录下的 对比结果\\ 文件夹（不要提交它）：
    摘要.txt         各类数量
    已改动.txt       仓库里有、本机内容不一样（本机更新过）
    本机已删除.txt   仓库里有、本机已经没有（改名或删除）
    本机新增.txt     本机有、仓库同目录里没有的代码和配置文件
    本机新目录.txt   本机有、仓库里整个没有的子文件夹（只列名字和代码文件数）
    本机清单.jsonl   本次对比的每个文件：路径、大小、SHA-256

比较时忽略换行符差异（Windows 的 CRLF 和 Git 的 LF 算同一个文件）。
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CODE_EXT = {".py", ".mjs", ".cjs", ".js", ".ts", ".tsx", ".cs", ".xaml", ".csproj", ".ps1", ".cmd", ".bat",
            ".json", ".jsonl", ".md", ".txt", ".yaml", ".yml", ".toml", ".css", ".html", ".ico", ".sln", ".meta"}
TEXT_EXT = CODE_EXT - {".ico"}
SKIP = {"node_modules", ".venv", "site-packages", "__pycache__", ".git", "python_embeded", "bin", "obj"}
MAX_BYTES = 5 * 1024 * 1024
COUNT_CAP = 5000

# 仓库目录 -> 本机目录（相对 --source；以 @ 开头的相对 --animateswap）
# 仓库里有意改过、不能被本机版本覆盖的文件
KEEP_REPO_VERSION = {"换脸/AnimateSwap/README.md"}

MAP = [
    ("混剪/矩阵制片", "矩阵制片"),
    ("混剪/MixCut源码", "WHFactory/project/work/mixcut-windows-main"),
    ("科普/WechatVideo", "WechatVideo"),
    ("共用/万物荟WWHP", "万物荟/WWHP"),
    ("共用/WHFactory项目", "WHFactory/project"),
    ("记忆与规则/工作区skills/skills", ".agents/skills"),
    ("换脸/AnimateSwap工作流", "AnimateSwap工作流"),
    ("换脸/AnimateSwap", "@"),
]


def tracked_files():
    """仓库里已提交进 Git 的文件（按目录分组）。本机克隆里没提交的副本不算。"""
    out = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z"], cwd=ROOT,
                         capture_output=True, check=True).stdout.decode("utf-8")
    by_dir = {}
    for name in out.split("\0"):
        if name:
            parent, _, base = name.rpartition("/")
            by_dir.setdefault(parent, set()).add(base)
    return by_dir


def digest(path):
    """SHA-256；文本文件（开头 8KB 没有 NUL 字节）先把 CRLF 换成 LF，换行符不同不算改动。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        head = f.read(8192)
        text = b"\0" not in head
        f.seek(0)
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk.replace(b"\r\n", b"\n") if text else chunk)
    return h.hexdigest()


def same(a, b):
    # 换行符归一后逐块比较，避免 \r\n 跨块切开造成误报：直接比整体哈希
    return digest(a) == digest(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=r"F:\codex")
    ap.add_argument("--animateswap", default=r"D:\AnimateSwap")
    ap.add_argument("--out", default=str(ROOT / "对比结果"))
    ap.add_argument("--apply-changed", action="store_true",
                    help="把“已改动”的文件从本机复制进仓库克隆（只覆盖仓库里的旧版本，本机原文件不动）")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    changed, gone, new_files, new_dirs, manifest, unmapped = [], [], [], [], [], []
    compared = 0
    to_copy = []
    pairs = []
    for repo_rel, src_rel in MAP:
        src = Path(args.animateswap) if src_rel == "@" else Path(args.source) / src_rel
        repo = ROOT / repo_rel
        if not repo.is_dir():
            continue
        if not src.is_dir():
            unmapped.append(f"{repo_rel}  （本机找不到 {src}）")
            continue
        pairs.append((repo, src, repo_rel))

    by_dir = tracked_files()
    for repo, src, repo_rel in pairs:
        for dirpath, dirnames, filenames in os.walk(repo):
            dirnames[:] = [d for d in dirnames if d != ".git"]
            here = Path(dirpath)
            rel_dir = here.relative_to(repo)
            src_dir = src / rel_dir
            key = (repo_rel + ("/" + rel_dir.as_posix() if rel_dir.as_posix() != "." else ""))
            tracked = by_dir.get(key, set())
            dirnames[:] = [d for d in dirnames if (key + "/" + d) in by_dir
                           or any(k.startswith(key + "/" + d + "/") for k in by_dir)]
            for name in sorted(tracked):
                rel = (rel_dir / name).as_posix()
                shown = f"{repo_rel}/{rel}"
                s = src_dir / name
                if not s.is_file():
                    gone.append(shown)
                    continue
                compared += 1
                digest_src = digest(s)
                manifest.append({"path": shown, "size": s.stat().st_size, "sha256": digest_src})
                if digest_src != digest(here / name):
                    changed.append(f"{shown}  （本机 {s.stat().st_size} 字节）")
                    if shown not in KEEP_REPO_VERSION:
                        to_copy.append((s, here / name))
            if not src_dir.is_dir():
                continue
            for entry in sorted(src_dir.iterdir()):
                if entry.is_file():
                    if (entry.name not in tracked and entry.suffix.lower() in CODE_EXT
                            and entry.stat().st_size <= MAX_BYTES):
                        new_files.append(f"{repo_rel}/{(rel_dir / entry.name).as_posix()}  （{entry.stat().st_size} 字节）")
                elif entry.is_dir() and entry.name not in SKIP and not any(
                        k == key + "/" + entry.name or k.startswith(key + "/" + entry.name + "/") for k in by_dir):
                    count = 0
                    for _, ds, fs in os.walk(entry):
                        ds[:] = [d for d in ds if d not in SKIP]
                        count += sum(1 for f in fs if Path(f).suffix.lower() in CODE_EXT)
                        if count >= COUNT_CAP:
                            break
                    label = f"{COUNT_CAP}+" if count >= COUNT_CAP else str(count)
                    new_dirs.append(f"{repo_rel}/{(rel_dir / entry.name).as_posix()}  （代码和配置文件 {label} 个）")

    def write(name, lines):
        # utf-8-sig：带 BOM，PowerShell 的 Get-Content 才不会把中文显示成乱码
        (out / name).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8-sig")

    write("已改动.txt", changed)
    write("本机已删除.txt", gone)
    write("本机新增.txt", new_files)
    write("本机新目录.txt", new_dirs)

    def group(lines, depth, top=40):
        counts = {}
        for line in lines:
            key = "/".join(line.split("  （")[0].split("/")[:depth])
            counts[key] = counts.get(key, 0) + 1
        return [f"{n:6d}  {k}" for k, n in sorted(counts.items(), key=lambda kv: -kv[1])[:top]]

    write("新增汇总.txt", ["== 本机新增的文件，按所在目录归类（前 40 个）"] + group(new_files, 6)
          + ["", "== 本机新增的子文件夹，按上级目录归类（前 40 个）"] + group(new_dirs, 5))
    (out / "本机清单.jsonl").write_text("\n".join(json.dumps(m, ensure_ascii=False) for m in manifest) + "\n",
                                        encoding="utf-8")
    summary = [
        f"对比了 {compared} 个仓库里已有的文件",
        f"已改动（本机内容更新过）：{len(changed)}",
        f"本机已删除或改名：{len(gone)}",
        f"本机新增的代码和配置文件（同目录）：{len(new_files)}",
        f"本机新增的子文件夹（仓库里没有）：{len(new_dirs)}",
    ] + [f"未对比：{u}" for u in unmapped]
    write("摘要.txt", summary)
    print("\n".join(summary))
    print(f"详细结果在 {out}")
    if args.apply_changed:
        import shutil
        for src_file, repo_file in to_copy:
            shutil.copy2(src_file, repo_file)
        print(f"已把 {len(to_copy)} 个本机更新过的文件复制进仓库（跳过 {len(changed) - len(to_copy)} 个保留仓库版本的）。")
        print("下一步：git add -u ; git commit -m \"同步本机更新\" ; git push")


if __name__ == "__main__":
    sys.exit(main())

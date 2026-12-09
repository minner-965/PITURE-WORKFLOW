"""Windows entry points for the MixCut and WeChat production lines."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from delivery import CHANNELS, HERE, OUTBOX, ROOT, WECHAT, WWHP, read


PYTHON = WECHAT / "_kit/runtime/python/python.exe"
POWERSHELL = WECHAT / "_kit/runtime/native/powershell/pwsh.exe"
SKILL = ROOT / ".agents/skills/wanwuhui-science-video"


def run(args, **kwargs):
    env = dict(kwargs.pop("env", os.environ), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    subprocess.run([str(a) for a in args], check=True, env=env, **kwargs)


def register_factory(spec_file):
    spec = read(spec_file)
    code = str(spec["code"])
    work = Path(os.environ.get("WWHP_RUN", WWHP / "run")) / "factory/work/wanwuhui_1125"
    rules = read(work / "制作规则.json") if (work / "制作规则.json").is_file() else {}
    batch = rules.get("zhenzhen_production", {})
    if code in batch.get("episodes", []):
        series = next((s for s in batch.get("series", []) if code in s["episodes"]), batch)
        layout = rules["branding"]["layout"][code]
        matches = (read(work / series["scripts"])[code] == spec["script"]
                   and read(work / series["recipes"])[code] == spec["recipe"]
                   and layout["title_lines"] == spec["title_lines"] and layout["accent_word"] == spec["accent_word"]
                   and rules["branding"]["intro_title_end_cue"][code] == spec.get("title_end_cue", 2))
        if not matches:
            raise ValueError(f"第 {code} 条已登记另一份稿件。请用新的片号或更新原工程。")
    else:
        # The production CLI is invoked directly so a user-supplied filename stays a literal argument.
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, [WWHP / "tools/pylib", WWHP / "scripts"])))
        run([WWHP / "tools/python/python.exe", "-B", "-X", "utf8", WWHP / "scripts/start.py",
             "add", spec_file], cwd=WWHP, env=env)
    return code


def studio():
    package = ROOT / "WHFactory"
    editor = HERE / "程序/MixCut/MixCut.exe"
    if not editor.is_file():
        raise FileNotFoundError(f"找不到矩阵版 MixCut：{editor}")
    outbox = OUTBOX / CHANNELS["factory"]
    outbox.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, MIXCUT_FACTORY_OUTBOX=str(outbox), MIXCUT_MATRIX_WORKSPACE=str(ROOT))
    launcher = package / "project/work/migration_factory/runtime/open-mixcut.ps1"
    run([POWERSHELL, "-NoProfile", "-File", launcher, "-Root", package, "-ProgramPath", editor], env=env)


def render_single(episode, *, publish=False):
    sys.path.insert(0, str(WECHAT / "_kit"))
    from science_workflow import render
    return render(Path(episode), run, publish=publish)


def main():
    parser = argparse.ArgumentParser(description="制作与交付万物荟的工厂混剪和公众号视频")
    cmd = parser.add_subparsers(dest="action", required=True)
    factory = cmd.add_parser("factory", help="打开 MixCut，或按片号重做工厂片")
    factory.add_argument("codes", nargs="*")
    article = cmd.add_parser("article", help="公众号制片队列，或单篇科普分镜工程")
    article.add_argument("selection", nargs="?", help="条数、status 或含有 plan.json 的文件夹")
    article.add_argument("--project-only", action="store_true", help="只生成工程预览并核验")
    cmd.add_parser("sync", help="归集有正式验收记录的成片")
    args = parser.parse_args()
    if args.action == "sync":
        run([PYTHON, "-B", HERE / "delivery.py", "sync"])
    elif args.action == "factory":
        if not args.codes:
            studio()
        else:
            if len(args.codes) == 1 and Path(args.codes[0]).suffix.lower() == ".json":
                codes = [register_factory(Path(args.codes[0]).resolve(strict=True))]
            else:
                codes = [f"{int(c):02}" for c in args.codes]
            run([WWHP / "wwh.cmd", "render", *codes], cwd=WWHP)
    else:
        selection = args.selection
        if not selection:
            run([WECHAT / "_kit/Workbench.cmd", "status"], cwd=WECHAT)
            selection = input("输入要制作的文章数量，或拖入单篇分镜工程目录（回车退出）：").strip().strip('"')
            if not selection:
                return
        if selection == "status":
            run([WECHAT / "_kit/Workbench.cmd", "status"], cwd=WECHAT)
        elif selection.isdecimal():
            if int(selection) < 1:
                raise ValueError("制作条数应大于零。")
            run([WECHAT / "_kit/Workbench.cmd", "batch", "--count", str(int(selection))], cwd=WECHAT)
        else:
            ep = Path(selection).resolve(strict=True)
            if ep.is_file() and ep.name == "plan.json":
                ep = ep.parent
            if not ep.is_dir():
                raise ValueError("请提供单篇分镜工程文件夹或 plan.json。原文资料可交给科普视频 Skill 编稿。")
            render_single(ep,publish=not args.project_only)
            if args.project_only:
                return
            run([PYTHON, "-B", HERE / "delivery.py", "single", ep])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"制作未完成：{exc}", file=sys.stderr)
        sys.exit(1)

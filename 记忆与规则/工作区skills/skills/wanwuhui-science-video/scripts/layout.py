"""Render the explicitly authored per-shot visual project."""
import argparse
from pathlib import Path
import sys

KIT=Path(__file__).resolve().parents[4]/'WechatVideo/_kit'
sys.path.insert(0,str(KIT))
from science_workflow import draw, visual_project


def build(ep, gsap=None):
    ep=Path(ep).resolve()
    visual_project(ep)
    return draw(ep)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('episode',type=Path)
    parser.add_argument('--gsap',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    build(args.episode,args.gsap)

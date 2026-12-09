"""Adapt Kijai's ComfyUI-WanVideoWrapper example 'wanvideo_2_1_14B_V2V_InfiniteTalk_example_02.json'
(video-to-video re-lipsync) to the local models: GGUF Q8 Wan2.1 I2V + InfiniteTalk, local wav2vec2, native umt5 via
WanVideoTextEmbedBridge, no vocal separation (the dub is already a clean voice), 25 fps, 480x848.
usage: python build_infinitetalk_wf.py EXAMPLE.json OUT.json"""
import json, sys

d = json.load(open(sys.argv[1], encoding="utf8"))
N = {n["id"]: n for n in d["nodes"]}
L = {l[0]: l for l in d["links"]}
next_node = [max(N) + 1]
next_link = [d.get("last_link_id", max(L)) + 1]


def drop_link(lid):
    l = L.pop(lid)
    src, dst = N.get(l[1]), N.get(l[3])
    if src:
        for o in src["outputs"]:
            if o.get("links") and lid in o["links"]:
                o["links"].remove(lid)
    if dst:
        for i in dst["inputs"]:
            if i.get("link") == lid:
                i["link"] = None


def drop_node(nid):
    for lid in [k for k, l in L.items() if nid in (l[1], l[3])]:
        drop_link(lid)
    N.pop(nid)


def connect(src, sslot, dst, dname):
    dn = N[dst]
    slot = next(k for k, i in enumerate(dn["inputs"]) if i["name"] == dname)
    if dn["inputs"][slot].get("link") is not None:
        drop_link(dn["inputs"][slot]["link"])
    lid = next_link[0]; next_link[0] += 1
    typ = N[src]["outputs"][sslot]["type"]
    L[lid] = [lid, src, sslot, dst, slot, typ]
    dn["inputs"][slot]["link"] = lid
    o = N[src]["outputs"][sslot]
    if o.get("links") is None:
        o["links"] = []
    o["links"].append(lid)


def new(t, pos, size, inputs, outputs, widgets, title=None):
    nid = next_node[0]; next_node[0] += 1
    n = {"id": nid, "type": t, "pos": list(pos), "size": list(size), "flags": {}, "order": nid, "mode": 0,
         "inputs": [{"name": a, "type": b, "link": None} for a, b in inputs],
         "outputs": [{"name": a, "type": b, "links": [], "slot_index": k} for k, (a, b) in enumerate(outputs)],
         "properties": {"Node name for S&R": t}, "widgets_values": widgets}
    if title:
        n["title"] = title
    N[nid] = n
    return nid


# models -> local files
N[120]["widgets_values"] = ["Wan2_1-InfiniteTalk_Single_Q8.gguf"]
N[122]["widgets_values"][0] = "wan2.1-i2v-14b-480p-Q8_0.gguf"
N[129]["widgets_values"] = ["wan_2.1_vae.safetensors", "bf16"]
N[138]["widgets_values"][0] = "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"
# wav2vec2 from the local file instead of the HF download node
connect(306, 0, 194, "wav2vec_model")
drop_node(137)
# no vocal separation: the dub is a clean TTS voice
connect(125, 0, 194, "audio_1")
drop_node(304); drop_node(303)
# text: native umt5 fp8 (already on disk) + bridge instead of the 11 GB bf16 encoder
x, y = N[241]["pos"]
drop_node(241)
clip = new("CLIPLoader", (x, y), (380, 110), [], [("CLIP", "CLIP")], ["umt5_xxl_fp8_e4m3fn_scaled.safetensors", "wan", "default"])
pos = new("CLIPTextEncode", (x, y + 140), (420, 130), [("clip", "CLIP")], [("CONDITIONING", "CONDITIONING")],
          ["一位中国男士对着镜头自然地说话，口型清晰，表情自然，眼神有交流，轻微的头部动作和手势，真实摄影"], title="提示词")
neg = new("CLIPTextEncode", (x, y + 300), (420, 130), [("clip", "CLIP")], [("CONDITIONING", "CONDITIONING")],
          ["色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，杂乱的背景，三条腿，嘴巴不动，眼神呆滞"],
          title="负面提示词")
bridge = new("WanVideoTextEmbedBridge", (x + 440, y + 140), (260, 50),
             [("positive", "CONDITIONING"), ("negative", "CONDITIONING")], [("text_embeds", "WANVIDEOTEXTEMBEDS")], [])
connect(clip, 0, pos, "clip"); connect(clip, 0, neg, "clip")
connect(pos, 0, bridge, "positive"); connect(neg, 0, bridge, "negative")
connect(bridge, 0, 128, "text_embeds")
# size / fps for the swapped 480x848 video; InfiniteTalk's audio features run at 25 fps
N[245]["widgets_values"] = [480]
N[246]["widgets_values"] = [848]
v = N[228]["widgets_values"]
v.update({"video": "", "force_rate": 25, "custom_width": 0, "custom_height": 0})
v["videopreview"] = {"hidden": False, "paused": False, "params": {}}
N[228]["title"] = "换好人的视频（上一个工作流的成片）"
N[125]["widgets_values"] = ["", None, None]
N[125]["title"] = "杨平配音（新文案）"
c = N[131]["widgets_values"]
c.update({"frame_rate": 25, "filename_prefix": "AnimateSwap/杨平对口型_左成片右原视频"})
c["videopreview"] = {"hidden": False, "paused": False, "params": {}}
# result-only output next to the side-by-side one
cx, cy = N[131]["pos"]
out = new("VHS_VideoCombine", (cx, cy + 700), (420, 600),
          [("images", "IMAGE"), ("audio", "AUDIO"), ("meta_batch", "VHS_BatchManager"), ("vae", "VAE")],
          [("Filenames", "VHS_FILENAMES")],
          {"frame_rate": 25, "loop_count": 0, "filename_prefix": "AnimateSwap/杨平对口型_成片", "format": "video/h264-mp4",
           "pix_fmt": "yuv420p", "crf": 16, "save_metadata": True, "trim_to_audio": True, "pingpong": False,
           "save_output": True, "videopreview": {"hidden": False, "paused": False, "params": {}}}, title="成片（配新配音）")
connect(301, 0, out, "images"); connect(254, 0, out, "audio")
# instructions
nid = next_node[0]; next_node[0] += 1
N[nid] = {"id": nid, "type": "MarkdownNote", "pos": [N[228]["pos"][0], N[228]["pos"][1] - 330], "size": [520, 300],
          "flags": {}, "order": nid, "mode": 0, "inputs": [], "outputs": [], "properties": {},
          "color": "#432", "bgcolor": "#653", "widgets_values": ["""## 杨平对口型（InfiniteTalk V2V）

基于 Kijai ComfyUI-WanVideoWrapper 官方示例 *V2V_InfiniteTalk_example_02*，只换成了本地模型。

1. 「换好人的视频」上传换人工作流的成片。
2. 「杨平配音（新文案）」上传用杨平音色生成的配音（wav）。
3. 点 Run。成片长度跟配音一致（配音比视频长时，从最后一帧接着生成）。

- 输出两个：「成片」和「左成片右原视频」对比。
- 25fps、480×848。横屏视频把 Width/Height 改成 848/480。
"""]}

d["nodes"] = list(N.values())
d["links"] = list(L.values())
d["last_node_id"] = max(N)
d["last_link_id"] = next_link[0] - 1
json.dump(d, open(sys.argv[2], "w", encoding="utf8"), ensure_ascii=False, indent=1)
print("nodes", len(N), "links", len(L), "->", sys.argv[2])

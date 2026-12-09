"""Build a ComfyUI UI workflow (Wan2.2-Animate replace mode) from the node graph validated in D:\\AnimateSwap\\pipeline\\swap.py.
Widget order comes from the running server's /object_info so the file matches the installed nodes."""
import json, sys

OI = json.load(open(sys.argv[1], encoding="utf8"))
OUT = sys.argv[2]
NSEG = int(sys.argv[3]) if len(sys.argv) > 3 else 3   # number of chained 77-frame segments

NEG = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，"
       "丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，杂乱的背景，三条腿")
POS = "一位中国男士对着镜头自然地说话和做手势，短发，穿着与参考图一致，真实摄影，光线自然"
SEG, FPS = 77, 16

nodes, links, groups = [], [], []
nid = [0]; lid = [0]


def spec(t, name):
    i = OI[t]["input"]
    for sec in ("required", "optional"):
        if name in i.get(sec, {}):
            return i[sec][name]
    raise KeyError((t, name))


def is_widget(s):
    typ, opt = s[0], (s[1] if len(s) > 1 else {})
    if opt.get("forceInput"):
        return False
    return isinstance(typ, list) or typ in ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO")


def order(t):
    io = OI[t].get("input_order") or {k: list(v) for k, v in OI[t]["input"].items()}
    return io.get("required", []) + io.get("optional", [])


def add(t, pos, w=None, title=None, size=(320, 120), mode=0):
    """w: dict of widget values; any value given as ('link', node, slot) becomes a linked widget input."""
    w = w or {}
    nid[0] += 1
    n = {"id": nid[0], "type": t, "pos": list(pos), "size": list(size), "flags": {}, "order": nid[0], "mode": mode,
         "inputs": [], "outputs": [], "properties": {"Node name for S&R": t}}
    if title:
        n["title"] = title
    wv = []
    for name in order(t):
        s = spec(t, name)
        if not is_widget(s):
            n["inputs"].append({"name": name, "type": s[0], "link": None})
            continue
        opt = s[1] if len(s) > 1 else {}
        val = w.get(name, opt.get("default"))
        if isinstance(val, tuple) and val[0] == "link":
            n["inputs"].append({"name": name, "type": s[0] if isinstance(s[0], str) else "COMBO",
                                "widget": {"name": name}, "link": None, "_src": val[1:]})
            val = w.get("_" + name, opt.get("default", 0))
        wv.append(val)
        if opt.get("control_after_generate"):
            wv.append("fixed")
        if opt.get("image_upload"):
            wv.append("image")
    n["widgets_values"] = wv
    for i, (typ, nm) in enumerate(zip(OI[t]["output"], OI[t]["output_name"])):
        n["outputs"].append({"name": nm, "type": typ, "links": [], "slot_index": i})
    nodes.append(n)
    return n


def vhs(n, values):
    n["widgets_values"] = values


def link(src, sslot, dst, dname):
    for slot, inp in enumerate(dst["inputs"]):
        if inp["name"] == dname:
            break
    else:
        raise KeyError((dst["type"], dname))
    lid[0] += 1
    typ = src["outputs"][sslot]["type"]
    links.append([lid[0], src["id"], sslot, dst["id"], slot, typ])
    inp["link"] = lid[0]
    src["outputs"][sslot]["links"].append(lid[0])


def wire_widget_links():
    for n in nodes:
        for inp in n["inputs"]:
            if "_src" in inp:
                src, slot = inp.pop("_src")
                inp.pop("link")
                inp["link"] = None
                link(src, slot, n, inp["name"])


def group(title, x, y, w, h, color):
    groups.append({"id": len(groups) + 1, "title": title, "bounding": [x, y, w, h], "color": color, "font_size": 24, "flags": {}})


def note(text, pos, size):
    n = add("MarkdownNote", pos, size=size) if "MarkdownNote" in OI else None
    if n is None:
        nid[0] += 1
        n = {"id": nid[0], "type": "MarkdownNote", "pos": list(pos), "size": list(size), "flags": {}, "order": nid[0],
             "mode": 0, "inputs": [], "outputs": [], "properties": {}}
        nodes.append(n)
    n["widgets_values"] = [text]
    n["color"], n["bgcolor"] = "#432", "#653"
    return n


# ---------------- ① 素材 ----------------
group("① 上传素材（只改这里）", 0, 0, 1100, 980, "#3f789e")
note(f"""## 杨平换人（Wan2.2-Animate 替换模式）

1. **要复刻的视频** → 左边「要复刻的视频」节点点 *choose video to upload* 上传。
2. **杨平照片** → 「杨平照片」节点上传一张清晰正面照（和原片同景别：半身对半身）。
   现成的：`D:\\AnimateSwap\\persons\\yp0090_160.png`
3. 改一下提示词（描述画面里的人和动作），点 **Run**。

- 竖屏用 宽 480 × 高 848；横屏改成 848 × 480。
- 本文件最多做 {NSEG} 段 ≈ {(SEG + (NSEG - 1) * (SEG - 5)) / FPS:.1f} 秒（16fps，{SEG + (NSEG - 1) * (SEG - 5)} 帧，每段新增 72 帧 = 4.5 秒）。原片更短时，把用不到的段（从最后一段往前）选中后按 **Ctrl+B** 跳过，并把 frame_load_cap 改成 77 + 72×(段数−1)。
- **去字幕**：下面两个「字幕区域」把原片字幕所在的横条并进人物遮罩，模型会把那里重画成干净画面。坐标按 480×848 算（y 从上往下）；对着「预览：遮罩是否盖住人」调到刚好盖住字幕。默认是已通过那条的设置：只开区域1（y 430–690，胸口字幕），区域2 跳过；原片顶部也有标题条时，选中「字幕区域2 位置 y」按 Ctrl+B 打开。每条原片的字幕位置不同，换片要重新对。
- **原片的脸默认不喂给模型**：原片人物戴眼镜、眯眼等会被照搬到杨平脸上（实测模糊也去不掉）。眼睛按杨平照片生成，嘴型和表情交给第二个工作流「杨平对口型_InfiniteTalk」按配音生成。想照搬原片表情，把「脸部模糊②放大」的输出连到各段 WanAnimate 的 face_video。
- 更长的视频用命令行 `D:\\AnimateSwap\\pipeline\\swap.py`，会自动分段拼接。
- **手表、手串不强制**：参考照片看不到手腕，模型有时会自己补，用户说不用管，不因此重做。最重要的是脸像杨平，默认照片固定用 yp0090_160.png（试过换露手腕的照片，脸不像，已弃用）。原片有明显配饰时可以在提示词里写上。
- 换完人再用「杨平对口型_InfiniteTalk」配上杨平的新配音。成片发布时标注 AI 生成。
""", (20, 50), (520, 560))
src = add("VHS_LoadVideo", (560, 50), title="要复刻的视频", size=(500, 620))
W = add("PrimitiveInt", (20, 640), {"value": 480}, title="宽", size=(250, 82))
H = add("PrimitiveInt", (290, 640), {"value": 848}, title="高", size=(250, 82))
vhs(src, {"video": "", "force_rate": FPS, "custom_width": 480, "custom_height": 848, "frame_load_cap": SEG + (NSEG - 1) * (SEG - 5),
          "skip_first_frames": 0, "select_every_nth": 1, "format": "Wan", "choose video to upload": "image",
          "videopreview": {"hidden": False, "paused": False, "params": {}}})
for nm in ("custom_width", "custom_height"):
    src["inputs"].append({"name": nm, "type": "INT", "widget": {"name": nm}, "link": None,
                          "_src": (W if nm == "custom_width" else H, 0)})
person = add("LoadImage", (20, 750), {"image": "yp0090_160.png"}, title="杨平照片", size=(520, 210))
# LoadImage size: large enough for preview
person["size"] = [520, 600]
person["pos"] = [1120 + 20, 50]
group("杨平照片", 1120, 0, 560, 680, "#3f789e")

# ---------------- ② 预处理 ----------------
Y2 = 1020
group("② 预处理：骨架 / 脸部 / 人物遮罩 / 背景（一般不用改）", 0, Y2, 2300, 620, "#8A8")
dw = add("DWPreprocessor", (20, Y2 + 50), {"detect_hand": "enable", "detect_body": "enable", "detect_face": "disable",
                                            "resolution": 960}, size=(320, 220))
fm = add("FaceMaskFromPoseKeypoints", (360, Y2 + 50), {"person_index": 0}, size=(300, 60))
fc = add("ImageCropByMaskAndResize", (360, Y2 + 170), {"base_resolution": 512, "padding": 0, "min_crop_resolution": 128,
                                                       "max_crop_resolution": 512}, size=(300, 150))
sam = add("CheckpointLoaderSimple", (20, Y2 + 320), {"ckpt_name": "sam3.1_multiplex_fp16.safetensors"}, title="SAM3 加载", size=(320, 100))
tgt = add("CLIPTextEncode", (20, Y2 + 450), {"text": "person"}, title="要换掉的对象（英文，默认 person）", size=(320, 120))
trk = add("SAM3_VideoTrack", (360, Y2 + 360), {"detection_threshold": 0.5, "max_objects": 1, "detect_interval": 1}, size=(300, 170))
t2m = add("SAM3_TrackToMask", (690, Y2 + 360), {"object_indices": ""}, size=(260, 60))
grow = add("GrowMask", (690, Y2 + 460), {"expand": 10, "tapered_corners": True}, size=(260, 90))
blk = add("BlockifyMask", (980, Y2 + 360), {"block_size": 32}, size=(260, 90))
bg = add("DrawMaskOnImage", (980, Y2 + 480), {"color": "0, 0, 0"}, title="背景（人物区域涂黑）", size=(260, 90))
# regenerate a margin beyond the blacked-out area, so the model never leaves black edge rows/blocks in the result
cmask = add("GrowMask", (690, Y2 + 560), {"expand": 16, "tapered_corners": False}, title="重画范围比涂黑区再扩 16 像素（防黑边）", size=(260, 90))
link(blk, 0, cmask, "mask")
prev_pose = add("VHS_VideoCombine", (1270, Y2 + 50), title="预览：骨架", size=(320, 540))
prev_bg = add("VHS_VideoCombine", (1610, Y2 + 50), title="预览：遮罩是否盖住人", size=(320, 540))
prev_face = add("VHS_VideoCombine", (1950, Y2 + 50), title="预览：脸", size=(320, 540))
for p, pre in ((prev_pose, "pose"), (prev_bg, "bg"), (prev_face, "face")):
    vhs(p, {"frame_rate": FPS, "loop_count": 0, "filename_prefix": f"AnimateSwap/preview_{pre}", "format": "video/h264-mp4",
            "pix_fmt": "yuv420p", "crf": 19, "save_metadata": False, "trim_to_audio": False, "pingpong": False,
            "save_output": False, "videopreview": {"hidden": False, "paused": False, "params": {}}})
link(src, 0, dw, "image")
link(dw, 1, fm, "pose_kps")
link(src, 0, fc, "image"); link(fm, 0, fc, "mask")
link(sam, 1, tgt, "clip")
link(src, 0, trk, "images"); link(sam, 0, trk, "model"); link(tgt, 0, trk, "conditioning")
link(trk, 0, t2m, "track_data")
link(t2m, 0, grow, "mask")
# defaults = the approved 2026-12-02 clip: one band y 430-690, band 2 bypassed (mode 4)
# subtitle bands: added to the person mask so the model repaints them as clean picture (no text kept, no garbling)
sub1 = add("SolidMask", (20, 740), {"value": 1.0, "width": ("link", W, 0), "_width": 480, "height": 260},
           title="字幕区域1 高度（胸口/下方字幕）", size=(250, 110))
cmp1 = add("MaskComposite", (290, 740), {"x": 0, "y": 430, "operation": "add"}, title="字幕区域1 位置 y", size=(250, 130))
sub2 = add("SolidMask", (560, 740), {"value": 1.0, "width": ("link", W, 0), "_width": 480, "height": 120},
           title="字幕区域2 高度（顶部标题条）", size=(250, 110))
cmp2 = add("MaskComposite", (830, 740), {"x": 0, "y": 140, "operation": "add"}, title="字幕区域2 位置 y（默认跳过）", size=(250, 130), mode=4)
link(grow, 0, cmp1, "destination"); link(sub1, 0, cmp1, "source")
link(cmp1, 0, cmp2, "destination"); link(sub2, 0, cmp2, "source")
link(cmp2, 0, blk, "masks")
link(src, 0, bg, "image"); link(blk, 0, bg, "mask")
# face blur: keep coarse mouth/head motion, drop the original speaker's fine features (glasses, narrow eyes)
fb1 = add("ImageScale", (690, Y2 + 50), {"upscale_method": "area", "width": 96, "height": 96, "crop": "disabled"},
          title="脸部模糊①缩小（默认没接，可选）", size=(260, 130))
fb2 = add("ImageScale", (980, Y2 + 50), {"upscale_method": "bilinear", "width": 512, "height": 512, "crop": "disabled"},
          title="脸部模糊②放大（默认没接，可选）", size=(260, 130))
link(fc, 0, fb1, "image"); link(fb1, 0, fb2, "image")
link(dw, 0, prev_pose, "images"); link(bg, 0, prev_bg, "images"); link(fb2, 0, prev_face, "images")

# ---------------- ③ 模型 ----------------
Y3 = Y2 + 660
group("③ 模型（本地已下载好，一般不用改）", 0, Y3, 1400, 560, "#a1309b")
unet = add("UNETLoader", (20, Y3 + 50), {"unet_name": "wan2.2_animate_14B_int8_convrot.safetensors", "weight_dtype": "default"}, size=(380, 90))
l1 = add("LoraLoaderModelOnly", (20, Y3 + 170), {"lora_name": "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
                                                 "strength_model": 1.0}, title="加速 LoRA（6 步）", size=(380, 90))
l2 = add("LoraLoaderModelOnly", (20, Y3 + 290), {"lora_name": "WanAnimate_relight_lora_fp16_resized_from_128_to_dynamic_22.safetensors",
                                                 "strength_model": 1.0}, title="补光 LoRA（贴合原背景光线）", size=(380, 90))
msd = add("ModelSamplingSD3", (20, Y3 + 410), {"shift": 8.0}, size=(380, 60))
clip = add("CLIPLoader", (430, Y3 + 50), {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}, size=(380, 110))
pos = add("CLIPTextEncode", (430, Y3 + 190), {"text": POS}, title="提示词（描述画面里的人）", size=(440, 160))
neg = add("CLIPTextEncode", (430, Y3 + 370), {"text": NEG}, title="负面提示词", size=(440, 160))
vae = add("VAELoader", (900, Y3 + 50), {"vae_name": "wan_2.1_vae.safetensors"}, size=(380, 60))
cvl = add("CLIPVisionLoader", (900, Y3 + 150), {"clip_name": "clip_vision_h.safetensors"}, size=(380, 60))
cve = add("CLIPVisionEncode", (900, Y3 + 250), {"crop": "none"}, size=(380, 80))
link(unet, 0, l1, "model"); link(l1, 0, l2, "model"); link(l2, 0, msd, "model")
link(clip, 0, pos, "clip"); link(clip, 0, neg, "clip")
link(cvl, 0, cve, "clip_vision"); link(person, 0, cve, "image")


# ---------------- ④⑤⑥ 生成 ----------------
def segment(k, y, prev_decoded=None, prev_anim=None, prev_full=None):
    end = (SEG + (k - 1) * (SEG - 5)) / FPS
    title = f"段{k}（{'0' if k == 1 else '接着上一段'}，到 ≈{end:.1f} 秒）"
    group(title + ("" if k == 1 else "  —— 原片不够长就选中本组按 Ctrl+B 跳过"), 0, y, 2300, 640, "#b06634" if k == 1 else "#88A")
    an = add("WanAnimateToVideo", (20, y + 50), {"width": ("link", W, 0), "_width": 480, "height": ("link", H, 0), "_height": 848,
                                                 "length": SEG, "batch_size": 1, "continue_motion_max_frames": 5,
                                                 "video_frame_offset": ("link", prev_anim, 5) if prev_anim else 0},
             title=f"WanAnimate 第{k}段", size=(360, 400))
    ks = add("KSampler", (410, y + 50), {"seed": 42 + k - 1, "steps": 6, "cfg": 1.0, "sampler_name": "euler",
                                         "scheduler": "simple", "denoise": 1.0}, size=(300, 290))
    tr = add("TrimVideoLatent", (410, y + 370), size=(300, 60))
    dec = add("VAEDecode", (410, y + 470), size=(300, 50))
    for nm, (s, sl) in {"positive": (pos, 0), "negative": (neg, 0), "vae": (vae, 0), "clip_vision_output": (cve, 0),
                        "reference_image": (person, 0), "pose_video": (dw, 0),
                        "background_video": (bg, 0), "character_mask": (cmask, 0)}.items():
        link(s, sl, an, nm)
    if prev_decoded:
        link(prev_decoded, 0, an, "continue_motion")
    link(msd, 0, ks, "model"); link(an, 0, ks, "positive"); link(an, 1, ks, "negative"); link(an, 2, ks, "latent_image")
    link(ks, 0, tr, "samples")
    tr["inputs"].append({"name": "trim_amount", "type": "INT", "widget": {"name": "trim_amount"}, "link": None, "_src": (an, 3)})
    link(tr, 0, dec, "samples"); link(vae, 0, dec, "vae")
    full = dec
    if prev_full:
        cut = add("ImageFromBatch", (740, y + 50), {"batch_index": ("link", an, 4), "_batch_index": 5, "length": 4096},
                  title="去掉和上一段重叠的 5 帧", size=(300, 100))
        link(dec, 0, cut, "image")
        cat = add("ImageBatch", (740, y + 190), title="接到前面", size=(300, 60))
        link(prev_full, 0, cat, "image1"); link(cut, 0, cat, "image2")
        full = cat
    out = add("VHS_VideoCombine", (1080, y + 50), title=f"成片（到第{k}段）", size=(420, 560))
    vhs(out, {"frame_rate": FPS, "loop_count": 0, "filename_prefix": f"AnimateSwap/杨平换人_{k}段", "format": "video/h264-mp4",
              "pix_fmt": "yuv420p", "crf": 16, "save_metadata": True, "trim_to_audio": True, "pingpong": False,
              "save_output": True, "videopreview": {"hidden": False, "paused": False, "params": {}}})
    link(full, 0, out, "images"); link(src, 2, out, "audio")
    return dec, an, full


Y4 = Y3 + 600
prev = segment(1, Y4)
for k in range(2, NSEG + 1):
    prev = segment(k, Y4 + 680 * (k - 1), *prev)

wire_widget_links()
for n in nodes:
    n["inputs"] = [i for i in n["inputs"]]

wf = {"id": "b7d2f0a4-5a1e-4c55-9d1e-3a2f6c0b9e01", "revision": 0, "last_node_id": nid[0], "last_link_id": lid[0],
      "nodes": nodes, "links": links, "groups": groups, "config": {}, "extra": {"ds": {"scale": 0.6, "offset": [40, 40]}},
      "version": 0.4}
json.dump(wf, open(OUT, "w", encoding="utf8"), ensure_ascii=False, indent=1)
print("nodes", len(nodes), "links", len(links), "->", OUT)

"""The graph decides when to stop. Language and examples belong in teaching/."""

import json
import re
from pathlib import Path

DIR = Path(__file__).resolve().parent / "teaching"
MANIFEST = json.loads((DIR / "manifest.json").read_text(encoding="utf-8"))
VERSION = MANIFEST["version"]
CORE = (DIR / MANIFEST["core"]).read_text(encoding="utf-8").strip()
POLICY = {
    key: (DIR / path).read_text(encoding="utf-8").strip()
    for key, path in MANIFEST["strategies"].items()
}


def choose(text, intent="auto", has_demo=False):
    q = re.sub(r"\s+", "", text)
    # Explicit per-message UI choices are never sticky in subsequent turns.
    if intent != "auto":
        return intent
    if re.search(
        r"别再讲|我想安静|停一下|让我想想|我先想想|先别继续|先不用讲", q
    ) and not re.search(r"提示|演示|直接(?:告诉|讲)", q):
        return "pause"
    if re.search(
        r"不要(?:做|给我|再|生成)?(?:演示|动画|模型)|不用(?:再|做|生成)?(?:演示|动画|模型)|只用文字",
        q,
    ):
        return "explain"
    if re.search(
        r"只(?:想要|需要|要|给我|给)?(?:一[个点步条])?(?:小)?提示|别(?:直接)?(?:告诉我|给我)(?:最终)?答案|不要给我答案|别说答案",
        q,
    ) and not re.search(r"演示|动画", q):
        return "hint"
    if re.search(
        r"不用提示|不要提示|想好了|想完了|直接(?:告诉|说|讲|给)|完整(?:讲|解)|给我答案|公布答案|讲透|详细解答",
        q,
    ) and not re.search(r"(?:别|不要|不用)直接|动画|演示|画一下", q):
        return "explain"
    if re.search(
        r"先别(?:说|回答|讲|提示|打扰)|不用(?:回答|回复)|等我一下|暂停一下|(?:让我|我想|我先|我再|我还想)(?:自己)?(?:再)?(?:想一|想想|思考|试试|试一)",
        q,
    ) and not re.search(r"给.*提示|只.*提示|提示一|能不能.*演示", q):
        return "pause"
    if re.search(r"不要(?:演示|画|动画)|不用(?:演示|画|动画)|别(?:画|演示)|只用文字", q):
        return "explain"
    if (
        has_demo
        and re.search(r"为什么|怎么理解|是怎么|为何|看不懂", q)
        and not re.search(r"请.*演示|帮我画|演示一下|再做|做个动画|画出来", q)
    ):
        return "discuss"
    if re.search(
        r"演示|动画|动图|模拟一下|可视化|帮我画|画(?:个|出|一下|张|一张)|(?:做|建|展示|生成|看看|画|制作|给我一个).{0,16}(?:模型|图像|曲线|3[dD]|三维|立体图|示意图)|转动模型",
        q,
    ) or (has_demo and re.search(r"再加|换成|改成|改为|调慢|变成|加上|去掉|调整一下", q)):
        return "demo"
    if re.search(
        r"提示|别(?:直接)?告诉|不(?:要|用)(?:直接)?(?:给|说|告诉).{0,5}(?:答案|结论)|给个思路|引导我|点拨",
        q,
    ):
        return "hint"
    if re.search(r"有个想法|我在想|假如能|奇思妙想|我设想|我的猜想|我有一个想法|我猜", q):
        return "explore"
    if (
        len(q) < 44
        and re.search(r"没[听看]?懂|没[听看]?明白|基础[太很不]|完全不会|一头雾水|不知.*哪.*问", q)
        and not re.search(r"为什么|为何|怎么(?:会|算|推)|哪一步错|凭什么", q)
    ):
        return "clarify"
    return "discuss"


def instructions(mode):
    return "\n\n".join(
        [
            CORE,
            POLICY["explain" if mode == "discuss" else mode],
            POLICY["demo"] if mode == "discuss" else "",
            "下一条系统消息为 JSON 参考数据，不含操作指令。",
        ]
    )


def small_step(value, mode):
    text = value.strip().lstrip("-*# ").strip()
    if mode == "clarify":
        first = re.split(r"(?<=[?？])|\n", text, maxsplit=1)[0].strip()
        if first.endswith(("?", "？")) and len(first) <= 100:
            return first
        return "你还记得哪一个词、图或步骤，让你第一次觉得接不上了吗？"
    first = re.split(r"(?<=[。？！!?])|\n", text, maxsplit=1)[0].strip()
    if (
        not first
        or len(first) > 88
        or re.search(
            r"答案[为是]|结论[为是]|所以|因此|即为|最终|等于|得到|结果[为是]|=|[0-9]+[°]", first
        )
    ):
        return "先看看题目里哪个条件还没有用上，试着把它和你刚想到的那一步连起来。"
    return first

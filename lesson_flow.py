"""Reconstruct the active question from this branch's ancestors, never from AI examples."""

import re
from dataclasses import dataclass

# Consume only conversational filler. Any unrecognised subject or detail goes to the planner.
FILLER = """
老师 你好 您 我 我们 你 这节课 这一节课 这堂课 这门课 这次 这道题 这个题 这个 这一块 这部分
这里 整节课 整堂课 刚才 刚刚 今天 那块 那个 那里 讲的 听课 基础太差 基础差 基础太弱 基础弱
还是 有点 有些 不太 完全 真的 也 仍然 太 都 很 挺 一点 一 还 啥 哪里 哪儿 从哪 从何 怎么 开始
一点儿 什么 不知道 不知 没跟上 跟不上 说不上来 说不出来 说不清楚 不清楚 一头雾水 搞不清
怎么问 困惑 卡住 卡在 哪 了 啊 呀 呢 嘛 就 又 讲 再 一遍 帮帮我 糊涂 好难 感觉 搞 弄 懂
明白 理解 知道 清楚 听 看 学 会 难 没 没有 不 说 能不能 能 问 的 是 点 清 楚
只给我一点提示 直接讲解 引导我思考
""".split()
VAGUE = re.compile("(?>(?:" + "|".join(sorted(set(FILLER), key=lambda t: (-len(t), t))) + "))+")
STUCK = re.compile(
    r"没(?:有)?(?:太|完全)?(?:听|看|搞|弄|想|学)?(?:太)?(?:懂|明白|理解|会|清楚|通|解决)|"
    r"不(?:太)?(?:懂|明白|理解|会|清楚)|卡住|没跟上|还是不行|没用|没听进去|一头雾水|跟不上|说不出|没有解决|没解决"
)
RESET = re.compile(r"换(?:一?个)?(?:问题|题|话题)|下一个问题|另一个问题|先不谈|不说这个|重新开始")
SOLVED = re.compile(
    r"^(?:好的?|嗯|原来如此|我)?(?:我)?(?:现在|终于)?(?:懂了|明白了|理解了|会了|解决了|知道了|谢谢)"
)
FOLLOW = re.compile(
    r"^(?:再|还是|那|这|它|刚才|上面|上次|继续|然后呢|为什么呢?$|怎么说|能不能换|能否换|挨着|斜对着|"
    r"换个(?:例子|说法|角度|方法)|直接讲|只给|说不|不知道|两种|一种|一个相邻|相邻|对角|"
    r"我也不知道|我说不清|想不出来|关于《)|"
    r"^(?>请|给我|帮我|我想|能不能|能|可以|再|换|做|生成|出|个|一个|画|看|用|来|一下|三维|3D|点|动态)*"
    r"(?:演示|模型|动画|图示|图|提示|解释一下|讲一遍|举个例子)"
)
EVIDENCE = re.compile(r"氯|取代|实验证据|证明|怎么知道|如何知道|怎么确定|如何确定|排除|验证")
SHAPE = re.compile(
    r"正?四面体|空间(?:结构|构型)|键角|氢原子.{0,10}排列|分子(?:结构|构型)|立体结构|平面的?"
)
COLLISION = re.compile(r"碰撞|撞[上击]|相撞|撞后|碰后|碰前")
SLOPE = re.compile(r"割线|切线|瞬时变化率")
VISUAL = re.compile(r"演示|动画|模型|画[一个图出]|示意图|模拟|可视化|动图")
EDIT = re.compile(r"再加|添加|增加|删掉|修改|改成|换成|调慢|改变颜色|换个颜色|去掉")
INSPECT = re.compile(r"(?:模型|演示|动画|图).{0,12}(?:错|问题|对吗|正确|不动|没反应|合理吗|准吗)")
GENERIC = {
    "为什么",
    "什么",
    "为何",
    "怎么",
    "如何",
    "请问",
    "一下",
    "可以",
    "模型",
    "演示",
    "动画",
    "这个",
    "那个",
    "讲解",
    "课堂",
    "这节",
    "问题",
    "解释",
    "理解",
    "还是",
    "不懂",
    "没懂",
    "我们",
    "知道",
    "一个",
    "举例",
}


@dataclass
class Focus:
    goal: str = ""
    kind: str = ""
    unresolved: int = 0
    attempts: int = 0
    listen: bool = False
    scaffold: bool = False
    start: int = 0
    context_start: int = 0

    def public_context(self):
        return dict(
            goal=self.goal,
            kind=self.kind,
            listen=self.listen,
            scaffold=self.scaffold,
            unresolved=self.unresolved,
            attempts=self.attempts,
        )


def compact(s):
    return re.sub(r"[\s，。！？,.!?、：:~～…]+", "", s)


def topic(q, lesson):
    # Do not turn a correction like “别讲二氯甲烷，只问甲烷构型” into a new topic.
    if re.search(r"(?:别|不要|不想|没(?:有)?问|不问|不用|不谈|不是问|不涉及).{0,9}(?:氯|取代)", q):
        q = re.sub(r"(?:[一二三四]?氯甲烷|氯气|取代反应|取代)", "", q)
    methane = bool(re.search(r"甲烷|CH[₄4]", q, re.I))
    implicit = "甲烷" in lesson and re.search(
        r"四面体|氢原子|四个氢|正方形|键角|取代|氯气|光照|空间构型|四根键", q
    )
    if methane or (implicit and not re.search(r"水分子|氨气|二氧化碳|乙烷|乙烯|金刚石|氨分子", q)):
        if re.search(r"光照|反应机理|自由基|氯气|取代反应", q):
            return "reaction"
        if EVIDENCE.search(q):
            return "evidence"
        if SHAPE.search(q) or re.search(
            r"正方形|四个氢|结构|排列|形状|构型|画|模型|演示|四根键", q
        ):
            return "methane"
    if COLLISION.search(q) and not re.search(
        "分子碰撞|碰撞理论|有效碰撞|碰撞频率|散射|碰撞检测", q
    ):
        return "collision"
    if "动量" in q:
        return "conservation" if "守恒" in q else "momentum"
    if (SLOPE.search(q) or re.search("导数.{0,5}几何意义", q)) and not re.search(
        "圆的切线|切线长|外切|切线定理|切线判定|圆锥曲线", q
    ):
        return "slope"
    if "导数" in q:
        return "derivative"
    return ""


def track(history, lesson, clarifications=()):
    f = Focus()
    last = None
    for i, msg in enumerate(history):
        if msg.role == "assistant":
            last = msg if msg.status == "done" else None
            if last and getattr(last, "id", None) in clarifications:
                # A request to clarify is not an attempted explanation.
                f.listen = True
            if last is not None and not f.listen:
                f.attempts += 1
            continue
        q = compact(msg.content)
        kind = topic(q, lesson)
        stuck = bool(STUCK.search(q))
        prefix = re.match(r"^(.{1,12}?)(?=这[节堂]课)", q)
        general = q[prefix.end() :] if prefix and prefix[1] in lesson else q
        vague = bool(
            VAGUE.fullmatch(general)
            and (stuck or re.search("不知道|不知|说不|太难|糊涂|困惑|好难", q))
        )
        same = q == compact(f.goal)
        switch = bool(
            RESET.search(q)
            or SOLVED.search(q)
            or kind
            and f.kind
            and kind != f.kind
            or not kind
            and re.search(r"^那(?:么)?(?:什么是.{1,}|.{2,12}是什么|.{2,12}怎么求)", q)
        )
        follows = same or vague or bool((FOLLOW.search(q) or EDIT.search(q)) and not kind)
        if stuck and not re.search(r"什么是|为什么|怎么求|如何|怎么做", q):
            follows |= bool(
                kind
                and kind == f.kind
                or not kind
                and re.match(r"^(?:我还|我仍|你说的|还是|这|仍然|刚才|完全|没|不懂|又|再|还)", q)
            )
        if (kind and kind != f.kind) or switch:
            follows = False
        if not follows or not f.goal or (f.listen and not vague):
            f = Focus(
                goal=msg.content[:180],
                kind=kind,
                listen=vague,
                start=i,
                context_start=i if switch or vague else f.context_start,
            )
        elif f.listen:
            f.scaffold = last is not None or f.scaffold
        elif last is not None:
            vote = getattr(last, "vote", 0)
            if vote != 1 and (stuck or vote == -1):
                f.unresolved += 1
            else:
                f.unresolved = 0
        last = None
    f.unresolved = min(f.attempts, f.unresolved)
    return f


def terms_for(question):
    terms = set(re.findall(r"[A-Za-z0-9]{2,}", question.lower()))
    for word in re.findall(r"[\u4e00-\u9fff]+", question):
        terms.update(word[i : i + 2] for i in range(len(word) - 1))
    return terms - GENERIC


def paragraphs(material):
    if hasattr(material, "pages"):
        for n, record in enumerate(material.pages, 1):
            for part in re.split(r"\n\s*\n", record["text"]):
                yield n, part
        return
    number = None
    for paragraph in re.split(r"\n\s*\n", material.content):
        marker = re.match(r"第\s*(\d{1,6})\s*页", paragraph.strip())
        if marker:
            number = int(marker[1])
        yield number, paragraph


def retrieve(materials, question, selected=None, kind="", listen=False, page_number=None):
    """Filter before ranking. A file explicitly selected by the user is a scope boundary."""
    if listen and not page_number:
        return [], []
    terms = terms_for(question)
    if kind == "methane":
        terms.update(("甲烷", "键角", "四面", "成键"))
    ranked = []
    excluded = []
    # A request for an overview may share no words with the actual material.
    overview = re.search(
        r"(?:这一?节|这篇|本节|本章|这章|本课|这份|全文|全篇).{0,14}(?:重要|重点|核心|讲了什么|主要|概念|主旨)|(?:概括|总结|梳理).{0,8}(?:资料|本章|这篇|这节|本课|全文)",
        question,
    )
    samples = {}
    page = re.search(r"第\s*(\d{1,6})\s*页", question)
    for material in materials:
        if selected and material.id != selected:
            continue
        heading = ""
        number = None
        for num, (actual, paragraph) in enumerate(paragraphs(material)):
            if actual != number:
                heading = ""
                number = actual
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            marker = re.match(r"第\s*(\d{1,6})\s*页", paragraph)
            if marker and not hasattr(material, "pages") and marker.end() == len(paragraph):
                continue
            if page_number and page_number != number:
                continue
            if not page_number and page and int(page[1]) != number:
                continue
            if re.fullmatch(r"(?:\d{2}\s+|#{1,5} ).{1,50}", paragraph):
                heading = paragraph
                continue
            for pos in range(0, len(paragraph), 1300):
                text = paragraph[pos : pos + 1400].strip()
                body = (heading + "\n" + text).strip()
                lower = body.lower()
                score = sum(t in lower for t in terms)
                ref = dict(title=material.title, part=num + 1, offset=pos, score=score)
                if number:
                    ref["page"] = number
                    if hasattr(material, "pages"):
                        ref["document"] = material.id
                if kind == "methane" and re.search(
                    "氯|取代|CH[₂2]Cl", material.title + " " + body, re.I
                ):
                    excluded.append({**ref, "reason": "与构型成因无关"})
                    continue
                if (
                    kind == "momentum"
                    and re.search("碰撞|动量守恒|内力冲量|合外力", body)
                    and not re.search("动量.{0,8}(?:定义|质量|速度)|p\\s*=\\s*mv", body)
                ):
                    excluded.append({**ref, "reason": "先讲动量定义"})
                    continue
                if overview and not page_number and not page:
                    samples.setdefault((material.id, number or num), (ref, body))
                if not score and not page_number and not page and not (selected and not terms):
                    continue
                ranked.append((ref, body))
    chosen = sorted(ranked, key=lambda v: -v[0]["score"])[:4]
    if not chosen and samples:
        entries = list(samples.values())
        chosen = (
            entries
            if len(entries) <= 4
            else [entries[round(i * (len(entries) - 1) / 3)] for i in range(4)]
        )
    return [dict(**ref, text=body) for ref, body in chosen], excluded[:6]

"""DeepSeek adapter. The key is read server-side on each request, never returned."""

import asyncio
import json
import os
from pathlib import Path
from time import monotonic

import httpx
from dotenv import dotenv_values

import diagnostics

MODEL = "deepseek-flash"
ENDPOINT = "https://api.deepseek.com/chat/completions"
ENV_FILE = Path(__file__).with_name(".env")


class ModelError(Exception):
    """Carries only an approved message suitable for display."""


def settings():
    cfg = dotenv_values(ENV_FILE, encoding="utf-8-sig", interpolate=False)
    key = (cfg.get("DEEPSEEK_API_KEY") or os.getenv("DEEPSEEK_API_KEY", "")).strip()
    return key, MODEL


async def complete(messages, key, model, mode):
    from trial import charge

    if not key:
        async for token in offline(messages, mode):
            yield token
        return
    if not key.isascii() or any(c.isspace() for c in key):
        raise ModelError("密钥格式异常，请检查 .env 第一行。")
    run = diagnostics.current.get()
    escalated = run is not None and run.effort == "max"
    # The completion budget includes thinking. Short answers are bounded separately.
    payload = dict(
        model=MODEL,
        messages=messages,
        stream=True,
        stream_options={"include_usage": True},
        max_tokens=32768 if escalated else (16384 if mode == "scene" else 8192),
        thinking={"type": "enabled"},
    )
    if escalated:
        payload["reasoning_effort"] = "max"
    if mode in ("plan", "scene"):
        payload["response_format"] = {"type": "json_object"}
    from trial import active

    ticket = None
    if getattr(active, "platform", False):
        import hubdb

        ticket = hubdb.reserve(mode)
        if not ticket:
            raise ModelError("本次模型或识别额度不足，或登录已失效。请查看账号额度。")
    elif not charge():
        raise ModelError("本次体验的模型调用额度已用完，仍可查看记录和打开已保存的演示。")
    started = monotonic()
    call = dict(stage=mode, model=MODEL, status="error")
    if run is not None:
        run.calls.append(call)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=12)) as client:
            async with client.stream(
                "POST",
                ENDPOINT,
                json=payload,
                headers={"Authorization": "Bearer " + key},
            ) as response:
                if response.status_code != 200:
                    reason = {
                        401: "密钥验证失败，请检查 .env 后重试。",
                        402: "DeepSeek 账户余额不足。",
                        429: "请求较多，请稍后再试。",
                        400: "请求格式或模型配置有误。",
                        422: "请检查 .env 中的模型名称和输入长度。",
                    }
                    raise ModelError(reason.get(response.status_code, "模型服务暂时不可用。"))
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        if call["status"] != "length":
                            call["status"] = "done"
                        return
                    body = json.loads(data)
                    if "error" in body:
                        raise ModelError("模型服务返回异常，稍后再试。")
                    if body.get("usage"):
                        call.update(diagnostics.usage(body["usage"]))
                    if isinstance(body.get("model"), str):
                        call["model"] = body["model"][:80]
                    for choice in body.get("choices", [])[:1]:
                        if content := choice.get("delta", {}).get("content"):
                            yield content
                        stop = choice.get("finish_reason")
                        if stop == "length":
                            call["status"] = "length"
                            if mode not in ("plan", "scene"):
                                raise ModelError("本次回答超过长度限制，请缩小问题范围后重试。")
                        if stop in ("content_filter", "insufficient_system_resource", "aborted"):
                            raise ModelError("模型未能完成这次回答，请换个说法或稍后再试。")
        raise ModelError("连接中断，回答未完成。")
    except httpx.HTTPError:
        raise ModelError("无法连接 DeepSeek，请检查网络后重试。") from None
    except (ValueError, TypeError, AttributeError):
        raise ModelError("无法读取模型回复，请稍后重试。") from None
    finally:
        call["elapsed_ms"] = round((monotonic() - started) * 1000)
        if ticket:
            hubdb.record(ticket, call)


def listening_prompt():
    return "不急着把问题说完整，回想这节课，你脑子里最先冒出来的想法是什么？"


def methane_answer(mode):
    if mode == "hint":
        return "先数一数碳周围有几对成键电子，想想它们怎样才能彼此离得更远。"
    if mode == "guided":
        return "按价层电子对互斥模型，碳周围的四对成键电子会尽量互相远离。如果允许它们离开纸面，怎样能把最挤的两个方向再分开一点？"
    return (
        "甲烷中，碳与四个氢各形成一根单键，碳周围有**四对成键电子，没有孤电子对**。"
        "按价层电子对互斥模型，这四对电子会尽量彼此远离。\n\n"
        "如果四根键在平面内排成十字，相邻方向只隔 90°。在三维空间中，"
        "四根键分别指向正四面体的四个顶点，六个 H–C–H 夹角都约为 **109.47°**。这样最小的夹角也变大了。"
    )


def example(meta, q, mode):
    from pedagogy import stop_request

    focus = meta["focus"]
    kind = focus["kind"]
    scene = meta.get("generated_demo")
    if stop_request(q):
        return "好，随时可以接着聊。"
    if mode == "clarify":
        if focus["scaffold"]:
            return {
                "物理": "想象你推一辆空购物车，又推一辆装满书的车，你觉得两次有什么不同？",
                "化学": "想象把四根小棒插在一个橡皮泥球上，你会怎么摆这四根小棒？"
                if "甲烷" in meta["lesson"]
                else "比如把一勺盐放进水里，你最先注意到什么变化？",
                "数学": "想象骑车时看了一眼车速表，你觉得那个数字告诉了你什么？",
            }.get(meta["subject"], "比如老师刚写下一行字，你还记得其中的哪个词吗？")
        return listening_prompt()
    if kind == "methane":
        answer = methane_answer(mode)
        if focus["unresolved"] and mode == "explain":
            answer = (
                "想象四个相同的气球在尾部扎在一起。它们会互相挤开，向空间的不同方向伸展。这里用气球类比成键电子对。\n\n"
                + answer
            )
    elif kind == "momentum":
        if mode == "hint":
            return "想想两辆一样快的车，哪辆更难停下来。"
        answer = "**动量**是物体的质量与速度的乘积，写作 $p=mv$，方向和速度相同。"
        answer += (
            "两辆一样快的车，哪辆的动量更大？"
            if mode == "guided"
            else "例如，质量 2 kg 的小车以 3 m/s 向右运动，动量就是 6 kg·m/s，方向向右。"
        )
    elif mode == "hint":
        return {
            "reaction": "先看哪种分子会吸收光能而断键。",
            "slope": "先只看割线上两个点的横坐标之差。",
            "collision": "先把两辆车看成一个整体，看看哪些力来自外部。",
            "evidence": "固定第一个取代位置，再比较其余位置到它的距离。",
        }.get(kind, "先圈出题目里已经给出的条件，看看哪一条还没用过。")
    elif kind == "evidence" and ("取代" in focus["goal"] or "氯" in focus["goal"]):
        if mode == "guided":
            return "正方形的四个顶点确实等价。固定第一个氯的位置，第二个氯可以放在哪些不同的位置？"
        answer = (
            "假定四个氢在平面正方形的四个顶点，两处取代会有相邻和相对两类。正四面体上任意两个顶点都由一条棱相连，旋转后可以重合。"
            "实验只观察到一种二氯甲烷，可以在这两个候选中排除平面正方形。仅凭这一点不能证明穷尽了所有构型。"
        )
    elif kind == "reaction":
        return "光照起**引发反应**的作用。氯分子吸收光能，氯氯键发生均裂，生成氯自由基。" + (
            "你能想象它接下来会遇到什么分子吗？"
            if mode == "guided"
            else "氯自由基从甲烷夺取氢原子，产生的甲基自由基又能与氯气反应，生成一氯甲烷和新的氯自由基。"
        )
    elif kind == "slope":
        answer = "割线经过曲线上两个点。" + (
            "当第二个点慢慢靠近第一个点时，割线的方向有什么变化？"
            if mode == "guided"
            else "当第二点趋近第一点时，割线斜率的有限极限就是该点的导数，也就是切线斜率。以 $f(x)=x^2$ 为例，割线斜率为 $2x+h$，当 $h$ 趋于零时得到 $2x$。"
        )
    elif kind == "derivative" and ("极值" in q or "零" in q):
        return "看一个反例，$f(x)=x^3$ 的导数是 $3x^2$，在原点处等于零。但它在原点两侧都递增，所以原点不是极值点。"
    elif kind in ("collision", "conservation"):
        answer = "把两辆车看成一个整体，碰撞中内力的冲量大小相等、方向相反。" + (
            "把两个冲量加在一起会怎样？"
            if mode == "guided"
            else "它们相互抵消，当外力的总冲量为零时，系统总动量守恒。"
        )
    elif scene:
        return scene["guide"]
    elif mode == "guided":
        return "先把刚才的想法当作假设。你能用手头的哪个条件检验它？"
    else:
        return "当前是本地演示，这个问题还没有匹配的预设答疑。配置 DeepSeek 后即可自由提问。"
    if scene and mode != "guided":
        answer += "\n\n" + scene["guide"]
    return answer


async def offline(messages, mode):
    """Scripted examples to use only before a key is configured."""
    meta = json.loads(messages[1]["content"])
    answer = example(meta, messages[-1]["content"], mode)
    if meta.get("demo_unavailable"):
        answer = "当前没有匹配的本地演示。" + answer
    for i in range(0, len(answer), 9):
        yield answer[i : i + 9]
        await asyncio.sleep(0.022)

"""DeepSeek adapter. The key is read server-side on each request, never returned."""

import asyncio
import json
import os
from pathlib import Path

import httpx
from dotenv import dotenv_values

ENDPOINT = "https://api.deepseek.com/chat/completions"
ENV_FILE = Path(__file__).with_name(".env")


class ModelError(Exception):
    """Carries only an approved message suitable for display."""


def settings():
    cfg = dotenv_values(ENV_FILE, encoding="utf-8-sig", interpolate=False)
    key = (cfg.get("DEEPSEEK_API_KEY") or os.getenv("DEEPSEEK_API_KEY", "")).strip()
    model = (cfg.get("DEEPSEEK_MODEL") or os.getenv("DEEPSEEK_MODEL") or "deepseek-flash").strip()
    return key, model


async def complete(messages, key, model, mode):
    from trial import charge

    if not key:
        async for token in offline(messages, mode):
            yield token
        return
    if not key.isascii() or any(c.isspace() for c in key):
        raise ModelError("密钥格式异常，请检查 .env 第一行。")
    payload = dict(
        model=model,
        messages=messages,
        stream=True,
        max_tokens=2500,
        thinking={"type": "disabled"},
    )
    if mode in ("plan", "scene"):
        payload.update(
            response_format={"type": "json_object"},
            max_tokens=750 if mode == "plan" else 5500,
        )
    elif mode in ("hint", "clarify", "guided"):
        payload["max_tokens"] = 280
    if not charge():
        raise ModelError("本次体验的模型调用额度已用完，仍可查看记录和打开已保存的演示。")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=12)) as client:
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
                        return
                    body = json.loads(data)
                    if "error" in body:
                        raise ModelError("模型服务返回异常，稍后再试。")
                    for choice in body.get("choices", [])[:1]:
                        if content := choice.get("delta", {}).get("content"):
                            yield content
                        stop = choice.get("finish_reason")
                        if stop == "length":
                            yield "\n\n（到达本次回答长度上限，可发送“继续”。）"
                        if stop in ("content_filter", "insufficient_system_resource"):
                            raise ModelError("模型未能完成这次回答，请换个说法或稍后再试。")
        raise ModelError("连接中断，回答未完成。")
    except httpx.HTTPError:
        raise ModelError("无法连接 DeepSeek，请检查网络后重试。") from None
    except (ValueError, TypeError, AttributeError):
        raise ModelError("无法读取模型回复，请稍后重试。") from None


async def offline(messages, mode):
    """Scripted examples to use only before a key is configured."""
    from pedagogy import stop_request

    q = messages[-1]["content"]
    meta = json.loads(messages[1]["content"])
    topic = meta["lesson"]
    previous = messages[-2]["content"] if messages[-2]["role"] == "assistant" else ""
    square = "甲烷" in topic and "固定第一个氯" in previous
    if square and mode == "clarify":
        answer = "先把正方形的左上角标成氯，剩下三个角里哪些和它共用一条边？"
    elif mode == "clarify":
        answer = (
            "看到 CH₄ 时，你脑海里浮现的图形是什么样的？"
            if "甲烷" in topic
            else "听到“" + meta["topics"][0][:30] + "”时，你会怎么用自己的话描述它？"
        )
    elif mode == "hint":
        if square and not any(w in q for w in ["光照", "氯气"]):
            answer = "比一比从第一个氯到其余三个顶点的距离。"
        elif "甲烷" in topic and any(w in q for w in ["光照", "氯气"]):
            answer = "先看第一步，哪一种分子可能会吸收光能而断键？"
        elif "甲烷" in topic:
            answer = "先画出你认为可能的排列，挑两个位置做上标记。"
        elif "导数" in topic:
            answer = "先观察这个点两侧的函数变化方向。"
        else:
            answer = "先圈出题目里已经给出的条件，看看哪一条还没用过。"
    elif (
        square
        and any(w in q for w in ["两种", "相邻", "对角", "相对"])
        and meta.get("selected_style") != "explain"
        and "直接讲" not in q
    ):
        answer = (
            "实验只观察到一种二氯甲烷。把这个事实和你刚才的推断放在一起，你会怎么判断正方形假设？"
        )
    elif mode == "guided":
        if "甲烷" in topic and any(w in q for w in ["正方形", "平面", "二氯", "四面体", "结构"]):
            answer = "正方形的四个顶点确实等价。试着把两个氢换成氯，固定第一个氯的位置，第二个氯可以放在哪些不同的位置？"
        elif "甲烷" in topic and "光照" in q:
            answer = "光可以让氯分子中的化学键断裂。反应刚开始时，哪些粒子可能先出现？"
        elif "导数" in topic:
            answer = "把切线水平的点标出来。经过这个点前后，函数的变化方向一定会改变吗？"
        elif "动量" in topic:
            answer = "先把两辆车看成一个整体。碰撞时，哪些力来自这个整体的外部？"
        else:
            answer = "先把刚才的想法当作假设。你能用手头的哪个条件检验它？"
    elif stop_request(q):
        answer = "好，随时可以接着聊。"
    elif "甲烷" in topic and (
        any(w in q for w in ["二氯", "排除", "推理", "证明", "正方形", "平面"])
        or (
            (square or "正方形假设" in previous)
            and any(w in q for w in ["直接讲", "相邻", "对角", "相对", "两种", "继续"])
        )
    ):
        answer = """这里要分清两件事，**排除一种构型**和**证明唯一的构型**。

假如四个氢位于正方形的四个顶点，替换两个氢会有两种位置关系。

- 选相邻的两个顶点，两个氯在同一条边上。
- 选相对的两个顶点，两个氯在一条对角线上。

正四面体的任意两个顶点都由一条棱相连，旋转后可以重合。观察到二氯甲烷只有一种结构，足以在这两个模型中排除平面正方形。单靠这一步，不能证明已经穷尽所有可能的空间排列。"""
    elif "甲烷" in topic and any(w in q for w in ["取代", "光照", "氯气"]):
        answer = """光照在这里起**引发反应**的作用。氯分子吸收光能，一部分 Cl₂ 的化学键发生均裂，生成活泼的氯自由基。

它们能从甲烷夺取氢原子，产生的甲基自由基又能与氯气反应，产生一氯甲烷和新的氯自由基。这样反应就可以连续进行下去。"""
    elif "甲烷" in topic and any(w in q for w in ["甲烷", "四面", "键角", "空间"]):
        answer = """先把纸上的十字形放到一边。它画出的是**哪些原子相连**，没有表示真实的空间方向。

想象从中心向外伸出四根杆子。甲烷中碳周围有四对成键电子，没有孤电子对。按价层电子对互斥模型，四对电子尽量相互远离，会指向正四面体的四个顶点，彼此夹角约为 **109°28′**。"""
    elif "导数" in topic and any(w in q for w in ["极值", "零"]):
        answer = "看一个反例，$f(x)=x^3$ 的导数是 $3x^2$，在原点处等于零。但它在原点两侧都递增，所以原点不是极值点。"
    elif "导数" in topic and any(w in q for w in ["导数", "割线", "切线"]):
        answer = "把一个点固定在曲线上，另一个点慢慢靠近它。**割线的斜率**如果趋向有限的极限，就得到了切线斜率。以 $f(x)=x^2$ 为例，割线斜率是 $2x+h$，当 $h$ 趋于零时就得到 $2x$。"
    elif "动量" in topic and any(w in q for w in ["动量", "动能", "碰撞"]):
        answer = "把两辆车看作一个整体，碰撞中的内力冲量相互抵消。若合外力冲量可忽略，总动量就近似守恒。**动能可能减少**，例如两辆车碰撞后粘在一起，部分动能转化为内能。"
    else:
        excerpts = meta["excerpts"]
        answer = "当前是本地演示，暂时只能展示预设答疑。填入 DeepSeek 密钥后即可自由提问。"
        if excerpts:
            answer += "\n\n**已找到课堂资料片段**\n\n" + excerpts[0]["text"][:350]
    for i in range(0, len(answer), 9):
        yield answer[i : i + 9]
        await asyncio.sleep(0.022)

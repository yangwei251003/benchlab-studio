"""Guard AI edits to existing acceptance scenarios. The user editor stays explicit."""
import json

GUIDE = (
    "首次用 write 创建 scenarios.json。用 cases 查目录、剩余时间，name 为序号可查单项。已有场景补测只用 append_cases，content 只放新增数组，"
    "不要重抄旧场景。若整稿被拦，旧名称顺序未变可用 append_cases 且 name=draft 只取本次整稿末尾新增项。"
    "发现旧断言失败先查代码。仅在需求明确改变或有证据表明用例有误时用 revise_case 单独订正，说明依据，"
    "不允许为通过测试而削弱断言。最后重新 verify。"
)


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("场景 JSON 有重复键，请逐项核对。")
    return value


def parse(text):
    if not isinstance(text, str) or not 0 < len(text) < 128000:
        raise ValueError("请提供非空 JSON，长度应少于 128000 字。")
    return json.loads(text, object_pairs_hook=_unique)


def encode(value, *, sort=False):
    return json.dumps(value, ensure_ascii=False, sort_keys=sort, separators=(",", ":"), allow_nan=False)


def _same(a, b):
    # JSON true and 1 are distinct even when Python equality says otherwise.
    return encode(a, sort=True) == encode(b, sort=True)


def protect(old, value):
    new = parse(value)
    if not isinstance(new, list):
        raise ValueError("scenarios.json 应为场景数组。")
    changes = [str(i + 1) for i, c in enumerate(old) if i >= len(new) or not _same(c, new[i])]
    if changes:
        raise ValueError("已拦截对原场景 " + "、".join(changes) + " 的改写或删除。" + GUIDE)


def append(old, value, *, draft=False):
    new = parse(value)
    if not isinstance(new, list):
        raise ValueError("append_cases 的 content 应是新增场景数组。")
    if draft:
        names = [c.get("name") if isinstance(c, dict) else None for c in new[:len(old)]]
        if names != [c["name"] for c in old]:
            raise ValueError("草稿与原场景名称或顺序不一致。请用 draft 查看草稿，再单独追加新增数组。")
        new = new[len(old):]
    if not new:
        raise ValueError("没有新增场景，原文件不变。")
    return encode(old + new), f"Codex 追加 {len(new)} 个场景，保留原 {len(old)} 个"


def revise(old, value):
    change = parse(value)
    if not isinstance(change, dict) or set(change) != {"before", "after", "reason"}:
        raise ValueError("revise_case 需要 before、after 两个完整的场景对象及 reason 订正依据。")
    reason = change["reason"]
    if isinstance(reason, str):
        # Full-width and nonbreaking spaces from Chinese editors are ordinary word gaps.
        reason = reason.translate({0x3000: " ", 0x00A0: " ", 0x202F: " "}).strip()
    if (not isinstance(reason, str) or not 4 <= len(reason) <= 180
            or not reason.isprintable()):
        raise ValueError("请用 4–180 字的一行说明本次订正依据。")
    for index, case in enumerate(old):
        if _same(case, change["before"]):
            if _same(case, change["after"]):
                raise ValueError("场景没有变化。")
            updated = [*old]
            updated[index] = change["after"]
            return encode(updated), f"Codex 订正场景 {index + 1} · {reason.strip()}"
    raise ValueError("before 与当前任何场景不符。请重新 read 原文件，保留并核对其他改动。")


def describe(cases, name):
    if name:
        if not name.isascii() or not name.isdecimal() or not 1 <= int(name) <= len(cases):
            raise ValueError("请指定有效场景序号，从 1 开始。留空可查目录。")
        return encode(cases[int(name) - 1])
    rows = []
    elapsed = 0
    for i, case in enumerate(cases, 1):
        steps = case["steps"]
        ms = sum(s[0] for s in steps)
        elapsed += ms
        rows.append([i, case["name"], len(steps), ms])
    return encode({"场景数": len(rows), "合计毫秒": elapsed,
                   "剩余场景数": 60 - len(rows), "剩余毫秒": 360000 - elapsed,
                   "序号、名称、步数、毫秒": rows})


def excerpt(project, name, ms):
    """Read bounded frames from a verified image, never from an old execution."""
    from .evidence import check
    from .workspace import read_json

    ok, status = check(project)
    if not ok:
        raise ValueError(status + "。请运行 verify 再读回放。")
    data = read_json(project / "build/simulation.json")
    trace = {"来源": "ARM 仿真", "固件": data["sha256"], "摘要": status}
    if not name:
        trace["序号、名称、帧数、断言、NACK"] = [
            [i, row["name"], len(row["frames"]), row["checks"], row["display"]["nacks"]]
            for i, row in enumerate(data["runs"], 1)
        ]
    else:
        if not name.isascii() or not name.isdecimal() or not 1 <= int(name) <= len(data["runs"]):
            raise ValueError("请指定现有场景序号，编号从 1 开始。")
        run = data["runs"][int(name) - 1]
        frames = run["frames"]
        if ms < 0 or ms % 10 or ms > frames[-1][0]:
            raise ValueError(f"起始时间须为 0 至 {frames[-1][0]} ms 之间的 10 ms 整数倍。")
        trace.update(场景=run["name"], 末帧毫秒=frames[-1][0],
                     输入从低位开始=[r["id"] for r in read_json(project / "io.json")["inputs"]],
                     列=data["columns"], 帧=frames[ms // 10:ms // 10 + 60])
    return encode(trace)

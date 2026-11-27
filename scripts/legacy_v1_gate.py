#!/usr/bin/env python3
"""Validate trusted workflow metadata without changing state or accessing services."""
import argparse
import hashlib
import json
import sys
from pathlib import Path, PurePosixPath


class InvalidInput(ValueError):
    pass


def obj(value, label):
    if not isinstance(value, dict):
        raise InvalidInput(f"{label} 必须是对象")
    return value


def text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise InvalidInput(f"{label} 必须是非空字符串")
    return value


def items(value, label, *, nonempty=False):
    if not isinstance(value, list) or (nonempty and not value):
        raise InvalidInput(f"{label} 必须是{'非空' if nonempty else ''}数组")
    return value


def names(value, label, *, nonempty=False):
    result = [text(x, label) for x in items(value, label, nonempty=nonempty)]
    if len(set(result)) != len(result):
        raise InvalidInput(f"{label} 不允许重复项")
    return result


def identity(record, label):
    obj(record, label)
    if type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        raise InvalidInput(f"{label}.schema_version 必须为整数 1")
    for key in ("project", "cycle"):
        text(record.get(key), f"{label}.{key}")


def indexed(records, label):
    result = {}
    for record in items(records, label):
        obj(record, label)
        key = text(record.get("id"), f"{label}.id")
        if key in result:
            raise InvalidInput(f"{label} 存在重复 id")
        result[key] = record
    return result


def _validate(state, task, mode, actor, receipt):
    if mode not in ("dispatch", "execute", "release"):
        raise InvalidInput("mode 必须为 dispatch / execute / release")
    text(actor, "actor")
    identity(state, "state")
    controller = text(state.get("controller"), "state.controller")
    if state.get("status") not in ("active", "paused"):
        raise InvalidInput("state.status 必须为 active / paused")
    stages = obj(state.get("stages"), "state.stages")
    statuses = {"not_started", "in_progress", "delivered", "accepted", "rework", "paused"}
    for n in range(1, 5):
        s = obj(stages.get(str(n)), f"stages.{n}")
        for key in ("cycle", "revision"):
            text(s.get(key), f"stages.{n}.{key}")
        if (not isinstance(s.get("status"), str) or s["status"] not in statuses
                or type(s.get("frozen")) is not bool):
            raise InvalidInput(f"stages.{n} 状态或 frozen 无效")
        obj(s.get("based_on"), f"stages.{n}.based_on")

    reasons = []

    def block(code, message):
        reasons.append({"code": code, "message": message})

    def same_identity(record, label):
        for key in ("project", "cycle"):
            if record[key] != state[key]:
                block("IDENTITY_MISMATCH", f"{label}.{key} 与当前调度不一致")

    def accepted(count):
        for n in range(1, count + 1):
            s = stages[str(n)]
            if s["cycle"] != state["cycle"]:
                block("CYCLE_MISMATCH", f"阶段{n}不属于当前轮次")
            if s["status"] != "accepted":
                block("UPSTREAM_NOT_ACCEPTED", f"阶段{n}尚未接受；准备工作也不能提前启动")
            elif not (s["frozen"] is True and isinstance(s.get("accepted_by"), str)
                      and s["accepted_by"].strip() and isinstance(s.get("acceptance_record"), str)
                      and s["acceptance_record"].strip()):
                block("INCOMPLETE_ACCEPTANCE", f"阶段{n}缺冻结、接受者或接受记录")
            for k in range(1, n):
                if s["based_on"].get(str(k)) != stages[str(k)]["revision"]:
                    block("STALE_ACCEPTANCE", f"阶段{n}引用的阶段{k}版本已失效")

    if state["status"] == "paused":
        block("WORKFLOW_PAUSED", "本轮已暂停，不派工或执行")

    if mode in ("dispatch", "execute"):
        identity(task, "task")
        same_identity(task, "task")
        for key in ("id", "revision", "executor", "authorized_by"):
            text(task.get(key), f"task.{key}")
        n = task.get("stage")
        if type(n) is not int or n not in range(1, 5):
            raise InvalidInput("task.stage 必须是 1 到 4 的单个整数")
        based_on = obj(task.get("based_on"), "task.based_on")
        paths = names(task.get("allowed_write_paths"), "task.allowed_write_paths", nonempty=True)
        for path in paths:
            parts = PurePosixPath(path).parts
            if (path.startswith("/") or path in (".", "./") or ".." in parts
                    or any(c in path for c in "*?[]\\:\n\r") or not parts):
                raise InvalidInput("写范围须为项目内明确的相对目录或文件，不接受上跳、绝对路径或通配符")
        if task["authorized_by"] != controller:
            block("UNAUTHORIZED_TASK", "任务签发者不是当前唯一总控")
        expected_actor = controller if mode == "dispatch" else task["executor"]
        if actor != expected_actor:
            block("ACTOR_MISMATCH", "调用者与本次总控/执行者身份不一致")
        accepted(n - 1)
        target = stages[str(n)]
        if target["cycle"] != state["cycle"]:
            block("CYCLE_MISMATCH", "目标阶段不属于当前轮次")
        if target["status"] not in ("not_started", "in_progress", "rework") or target["frozen"]:
            block("TARGET_NOT_EDITABLE", "目标阶段已冻结、已接受或已暂停；须先有有效返工裁定")
        for k in range(1, n):
            if based_on.get(str(k)) != stages[str(k)]["revision"]:
                block("STALE_TASK", f"任务未绑定当前阶段{k}版本")
        for k in range(n + 1, 5):
            if stages[str(k)]["status"] != "not_started":
                block("DOWNSTREAM_NOT_RESET", f"阶段{k}仍有活动/冻结结论；先处理受影响的下游状态")
        if mode == "execute":
            grant = obj(state.get("grant"), "state.grant")
            expected = {"stage": n, "task": task["id"], "task_revision": task["revision"],
                        "executor": task["executor"]}
            if any(type(grant.get(k)) is not type(v) or grant.get(k) != v for k, v in expected.items()):
                block("GRANT_MISMATCH", "当前放行与阶段/卡/卡版本/执行者不完全相符")
    else:
        accepted(4)
        if actor != controller:
            block("ACTOR_MISMATCH", "发布裁定调用者不是当前总控")
        release = obj(state.get("release"), "state.release")
        for key in ("candidate", "target", "stage4_revision", "authorized_by",
                    "authorization_record", "requirements_record"):
            text(release.get(key), f"release.{key}")
        if release["authorized_by"] != controller:
            block("UNAUTHORIZED_RELEASE", "缺当前总控在既有用户授权内的发布裁定")
        if release["stage4_revision"] != stages["4"]["revision"]:
            block("RELEASE_BINDING_MISMATCH", "候选版本未绑定当前阶段四接受版本")
        required = indexed(release.get("required_journeys"), "release.required_journeys")
        if not required:
            raise InvalidInput("发布至少声明一条需求驱动的关键链，不能用空列表刷绿")
        expected_steps = {key: names(r.get("steps"), "required_journey.steps", nonempty=True)
                          for key, r in required.items()}
        required_checks = names(release.get("required_checks"), "release.required_checks")
        identity(receipt, "receipt")
        same_identity(receipt, "receipt")
        for key in ("candidate", "target"):
            text(receipt.get(key), f"receipt.{key}")
            if receipt[key] != release[key]:
                block("RELEASE_BINDING_MISMATCH", f"公网证据的{key}与候选/目标不同")
        if receipt.get("via_target_entry") is not True or receipt.get("uses_real_request_shapes") is not True:
            block("TARGET_PATH_UNVERIFIED", "未证明经过实际目标入口/代理及真实请求形态")
        observed = indexed(receipt.get("journeys"), "receipt.journeys")
        checks = indexed(receipt.get("checks"), "receipt.checks")
        for key, steps in expected_steps.items():
            actual = observed.get(key, {})
            done = items(actual.get("steps", []), "journey.steps")
            cursor = iter(done)
            ordered = all(any(value == expected for value in cursor) for expected in steps)
            if (actual.get("result") != "passed" or not ordered
                    or not isinstance(actual.get("record"), str) or not actual["record"].strip()):
                block("INCOMPLETE_JOURNEY", f"关键链{key}缺顺序步骤、成功结论或原件引用")
        for key in required_checks:
            actual = checks.get(key, {})
            if (actual.get("result") != "passed" or not isinstance(actual.get("record"), str)
                    or not actual["record"].strip()):
                block("REQUIRED_CHECK_UNPASSED", f"必要拒绝/持久事实检查{key}尚未通过")

    return {"allowed": not reasons, "mode": mode, "reasons": reasons}


def validate(state, task=None, *, mode="dispatch", actor="", receipt=None):
    """Return a decision; INVALID_INPUT is a data error, not a product defect."""
    try:
        return _validate(state, task, mode, actor, receipt)
    except InvalidInput as exc:
        return {"allowed": False, "mode": mode, "error": True,
                "reasons": [{"code": "INVALID_INPUT", "message": str(exc)}]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, help="Trusted current state JSON or read-only projection")
    parser.add_argument("--task", help="One signed stage card JSON; required for dispatch/execute")
    parser.add_argument("--receipt", help="Target-environment evidence JSON; required for release")
    parser.add_argument("--mode", choices=("dispatch", "execute", "release"), required=True)
    parser.add_argument("--actor", required=True, help="Current controller/executor identity")
    args = parser.parse_args()
    if (args.mode == "release" and (not args.receipt or args.task)
            or args.mode != "release" and (not args.task or args.receipt)):
        parser.error("dispatch/execute 仅用 --task；release 仅用 --receipt")
    try:
        state = json.loads(Path(args.state).read_text(encoding="utf-8"))
        task = json.loads(Path(args.task).read_text(encoding="utf-8")) if args.task else None
        receipt = json.loads(Path(args.receipt).read_text(encoding="utf-8")) if args.receipt else None
        result = validate(state, task, mode=args.mode, actor=args.actor, receipt=receipt)
        payload = {"state": state, "task": task, "receipt": receipt, "mode": args.mode, "actor": args.actor}
        payload["checker_digest"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        result["input_digest"] = hashlib.sha256(json.dumps(
            payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
    except (OSError, UnicodeError, ValueError) as exc:
        result = {"allowed": False, "mode": args.mode, "error": True,
                  "reasons": [{"code": "INPUT_READ_ERROR", "message": str(exc)}]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result.get("error") else (0 if result["allowed"] else 1)


if __name__ == "__main__":
    sys.exit(main())

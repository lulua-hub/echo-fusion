import time


class InferenceError(Exception):
    pass


def safe(s):
    return s


def infer(system, context, options, limit):
    from planner import choose

    start = time.monotonic()
    try:
        return str(
            choose(system.split("以下为可选编号")[0] + context, options) + 1
        ), round(time.monotonic() - start, 2)
    except Exception as exc:
        raise InferenceError("请配置本机模型或切换快速查询") from exc

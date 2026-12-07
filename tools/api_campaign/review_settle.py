"""Review the scored settle repeats for an expected vehicle revision over MCP stdio."""
import argparse
import asyncio
import json
from pathlib import Path
import sys


def review(result, job, revision):
    plan = result["plan"]
    if result["jobId"] != job or plan["revision"] != revision or plan["protocol"] != "vehicle.settle/v1":
        raise ValueError("The job, pinned revision or protocol differs from the requested settle review")
    if result["state"] != "completed":
        raise ValueError(f"Job is {result['state']}: {result.get('reason') or 'no terminal score'}")
    expected = list(range(1, plan["repeats"] + 1))
    if not expected or [row["number"] for row in result["repeats"]] != expected:
        raise ValueError("Missing or out-of-order repeat receipts")

    repeats = []
    for row in result["repeats"]:
        receipt = row["receipt"]
        if (receipt["observed"]["revision"] != revision or not receipt["recordingCompleted"]
                or receipt["scenario"] != "settle" or receipt["scenarioStatus"] not in ("passed", "failed")):
            raise ValueError("Repeat has no completed, scored recording for the requested revision")
        failed = [name for name, passed in receipt["checks"].items() if passed is False]
        repeats.append({
            "number": row["number"],
            "runtime": receipt["runtime"],
            "observed": receipt["observed"],
            "recordingStatus": receipt["recordingStatus"],
            "scenarioStatus": receipt["scenarioStatus"],
            "qualificationStatus": receipt["qualificationStatus"],
            "failedChecks": failed,
            "reason": receipt.get("reason"),
            "pinnedLimitsForFailedChecks": {
                name: limit for name, limit in plan.get("scoreLimits", {}).items() if name in failed
            },
            "settledRelativeSpeedMps": receipt["metrics"].get("settled_relative_speed_m_s"),
            "receiptSha256": row["sha256"],
            "telemetrySha256": receipt["telemetrySha256"],
        })
    return {"jobId": job, "revision": revision, "protocol": plan["protocol"], "repeats": repeats}


async def fetch(store, job):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = Path(__file__).with_name("harness_mcp.py")
    params = StdioServerParameters(command=sys.executable, args=["-B", str(server), "--store", str(store)])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            reply = await session.call_tool("beamng_test_result", {"job_id": job})
            if reply.isError:
                raise ValueError(reply.content[0].text)
            if reply.structuredContent is not None:
                return reply.structuredContent
            return json.loads(reply.content[0].text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, type=Path)
    parser.add_argument("--job", required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        result = asyncio.run(fetch(args.store.resolve(), args.job))
        report = review(result, args.job, args.revision)
    except Exception as exc:
        # Reserve exit 1 for a scored failure, including when the MCP server cannot start.
        parser.exit(2, f"{exc}\n")
    print(json.dumps(report, indent=2))
    return int(any(row["scenarioStatus"] == "failed" for row in report["repeats"]))


if __name__ == "__main__":
    sys.exit(main())

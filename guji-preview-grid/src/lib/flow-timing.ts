/** 加页各步的前端耗时：从点击起算，lap 记一步的结束（每步耗时 = 距上一个 lap），
 *  发给开发服务器写进 logs/add-timing.jsonl（kind=browser），与后端 add 记录按页码对照。
 *  只记账不参与流程：发送失败无声。 */

export interface FlowStep {
  name: string;
  secs: number;
}

export class FlowTiming {
  private steps: FlowStep[] = [];
  private last = performance.now();

  readonly page: number;
  readonly chain: "advance" | "add";

  constructor(page: number, chain: "advance" | "add") {
    this.page = page;
    this.chain = chain;
  }

  has(name: string): boolean {
    return this.steps.some((step) => step.name === name);
  }

  lap(name: string): void {
    const now = performance.now();
    this.steps.push({ name, secs: Math.round((now - this.last) / 10) / 100 });
    this.last = now;
  }

  send(ok = true): void {
    // keepalive：跳到新页后请求仍要送出
    void fetch("/dataset/page-tool", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ action: "timing", page: this.page, chain: this.chain, ok, steps: this.steps }),
      keepalive: true,
    }).catch(() => {});
  }
}

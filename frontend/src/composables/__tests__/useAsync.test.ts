import { describe, expect, it } from "vitest";
import { useAsync } from "../useAsync";

describe("useAsync", () => {
  it("tracks data, loading and errors", async () => {
    const state = useAsync(async (x: number) => {
      if (x < 0) throw new Error("négatif");
      return x * 2;
    });
    const pending = state.run(2);
    expect(state.loading.value).toBe(true);
    expect(await pending).toBe(4);
    expect(state.data.value).toBe(4);
    expect(state.loading.value).toBe(false);
    expect(await state.run(-1)).toBeNull();
    expect(state.error.value).toBe("négatif");
    expect(state.data.value).toBeNull(); // no stale result next to the error
  });

  it("keeps only the latest call", async () => {
    let release: (v: string) => void = () => {};
    const slow = new Promise<string>((r) => (release = r));
    const state = useAsync((v: string) => (v === "slow" ? slow : Promise.resolve(v)));
    const first = state.run("slow");
    await state.run("fast");
    release("slow");
    await first;
    expect(state.data.value).toBe("fast");
  });
});

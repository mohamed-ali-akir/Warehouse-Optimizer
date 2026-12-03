import { ref, shallowRef, type Ref, type ShallowRef } from "vue";

export interface AsyncState<T, A extends unknown[]> {
  data: ShallowRef<T | null>;
  error: Ref<string | null>;
  loading: Ref<boolean>;
  run: (...args: A) => Promise<T | null>;
}

/** Wrap an async function with loading / error state; only the latest call wins. */
export function useAsync<T, A extends unknown[]>(fn: (...args: A) => Promise<T>): AsyncState<T, A> {
  const data = shallowRef<T | null>(null);
  const error = ref<string | null>(null);
  const loading = ref(false);
  let token = 0;

  async function run(...args: A): Promise<T | null> {
    const current = ++token;
    loading.value = true;
    error.value = null;
    try {
      const result = await fn(...args);
      if (current === token) data.value = result;
      return result;
    } catch (e) {
      if (current === token) {
        // Never show a stale result next to the error of a newer request.
        data.value = null;
        error.value = e instanceof Error ? e.message : String(e);
      }
      return null;
    } finally {
      if (current === token) loading.value = false;
    }
  }

  return { data, error, loading, run };
}

import axios, { AxiosError } from "axios";
import { ReviewRespSchema } from "./schema";
import type { SnippetReq } from "./schema";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000",
  timeout: 30000,
});

const MAX_RETRIES = 2;
const RETRY_DELAY_MS = 500;

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

function isRetryable(error: AxiosError): boolean {
  if (!error.response) return true; // network error
  const { status } = error.response;
  return status === 429 || status >= 500;
}

async function withRetry<T>(fn: () => Promise<T>, retries = MAX_RETRIES): Promise<T> {
  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      return await fn();
    } catch (err) {
      if (err instanceof AxiosError && isRetryable(err) && attempt < retries) {
        await sleep(RETRY_DELAY_MS * 2 ** attempt);
        continue;
      }
      if (err instanceof AxiosError && err.response) {
        const detail = (err.response.data as { detail?: string })?.detail;
        throw new Error(detail ?? `Request failed (${err.response.status})`);
      }
      throw err;
    }
  }
  throw new Error("Max retries exceeded");
}

export async function reviewSnippet(req: SnippetReq) {
  return withRetry(async () => {
    const { data } = await api.post("/v1/review/snippet", req);
    const parsed = ReviewRespSchema.safeParse(data);
    if (!parsed.success) {
      console.error("Schema validation failed:", parsed.error);
      throw new Error("Invalid response from server");
    }
    return parsed.data;
  });
}

export async function health() {
  const { data } = await api.get("/v1/health");
  return data as {
    ok: boolean;
    version?: string;
    uptime_s?: number;
    baseline_loaded?: string[];
    transformer_loaded?: string[];
    loaded_models?: string[];
    [k: string]: unknown;
  };
}

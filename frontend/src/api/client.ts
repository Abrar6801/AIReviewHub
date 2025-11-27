import axios from "axios";
import { ReviewRespSchema } from "./schema";
import type { SnippetReq } from "./schema";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000",
  timeout: 15000,
});

export async function reviewSnippet(req: SnippetReq) {
  const { data } = await api.post("/v1/review/snippet", req);
  const parsed = ReviewRespSchema.safeParse(data);
  if (!parsed.success) {
    console.error(parsed.error);
    throw new Error("Invalid response from server");
  }
  return parsed.data;
}

export async function health() {
  const { data } = await api.get("/v1/health");
  return data as {
    ok: boolean;
    baseline_loaded?: string[];
    transformer_loaded?: string[];
    loaded_models?: string[]; // backward compat
    [k: string]: unknown;
  };
}

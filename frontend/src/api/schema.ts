import { z } from "zod";

export const FindingSchema = z.object({
  file_path: z.string(),
  line_start: z.number(),
  line_end: z.number(),
  category: z.enum(["bug", "style", "clean"]),
  severity: z.enum(["LOW", "MED", "HIGH"]).catch("LOW"),
  confidence: z.number().min(0).max(1),
  explanation: z.string(),
});

export const ReviewRespSchema = z.object({
  review_id: z.string(),
  findings: z.array(FindingSchema),
  latency_ms: z.number(),
});

export type Finding = z.infer<typeof FindingSchema>;
export type ReviewResp = z.infer<typeof ReviewRespSchema>;

export const Lang = ["python", "javascript"] as const;
export type Lang = (typeof Lang)[number];

export const SnippetReqSchema = z.object({
  lang: z.enum(["python", "javascript"]),
  file_path: z.string().optional(),
  code: z.string().min(1, "Code is required"),
  mode: z.enum(["BEGINNER", "PRO"]).default("BEGINNER"),
});
export type SnippetReq = z.infer<typeof SnippetReqSchema>;

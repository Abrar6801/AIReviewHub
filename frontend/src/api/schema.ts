import { z } from "zod";

export const FindingSchema = z.object({
  file_path: z.string(),
  line_start: z.number(),
  line_end: z.number(),
  // .catch() so an unrecognised category degrades to "style" instead of
  // failing safeParse and blanking the whole result. severity already did
  // this; category did not, so one new backend category would have shown the
  // user "Invalid response from server" instead of their findings.
  category: z.enum(["bug", "style", "clean"]).catch("style"),
  severity: z.enum(["LOW", "MED", "HIGH"]).catch("LOW"),
  confidence: z.number().min(0).max(1),
  explanation: z.string(),
  // Which analyser produced the finding, surfaced in PRO mode.
  tool: z.string().nullish(),
  rule_id: z.string().nullish(),
});

export const ReviewRespSchema = z.object({
  review_id: z.string(),
  findings: z.array(FindingSchema),
  latency_ms: z.number(),
  cached: z.boolean().nullish(),
});

export type Finding = z.infer<typeof FindingSchema>;
export type ReviewResp = z.infer<typeof ReviewRespSchema>;

export const Lang = ["python", "javascript"] as const;
export type Lang = (typeof Lang)[number];

export const Mode = ["BEGINNER", "PRO"] as const;
export type Mode = (typeof Mode)[number];

export const SnippetReqSchema = z.object({
  lang: z.enum(["python", "javascript"]),
  file_path: z.string().optional(),
  code: z.string().min(1, "Code is required"),
  mode: z.enum(["BEGINNER", "PRO"]).default("PRO"),
});
export type SnippetReq = z.infer<typeof SnippetReqSchema>;

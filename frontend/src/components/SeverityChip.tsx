import { Chip } from "@mui/material";

type Severity = "LOW" | "MED" | "HIGH";
type ChipColor = "default" | "warning" | "error";

const COLOR_MAP: Record<Severity, ChipColor> = {
  HIGH: "error",
  MED: "warning",
  LOW: "default",
};

export default function SeverityChip({ severity }: { severity: Severity }) {
  return (
    <Chip
      size="small"
      label={severity}
      color={COLOR_MAP[severity] ?? "default"}
      variant="outlined"
    />
  );
}

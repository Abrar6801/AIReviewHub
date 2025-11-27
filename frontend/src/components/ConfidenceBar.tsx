import { Box, LinearProgress, Typography } from "@mui/material";

export default function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  return (
    <Box sx={{ width: "100%" }}>
      <Box sx={{ display: "flex", alignItems: "center", mb: 0.5 }}>
        <Typography variant="caption" sx={{ opacity: 0.7 }}>
          Confidence: {pct}%
        </Typography>
      </Box>
      <LinearProgress variant="determinate" value={pct} />
    </Box>
  );
}

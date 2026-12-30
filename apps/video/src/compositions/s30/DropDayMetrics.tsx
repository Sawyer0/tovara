import type React from "react";
import { AnimatedMetric } from "../../components/stage";
import type { ThemeMode } from "../../theme";

export const DropRushMetrics: React.FC<{ readonly themeMode: ThemeMode }> = ({ themeMode }) => (
  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
    <AnimatedMetric
      compact
      label="Size-Curve Cash Trap"
      prefix="$"
      sublabel="Dead XS / XXL inventory"
      themeMode={themeMode}
      tone="amber"
      toValue={14800}
    />
    <AnimatedMetric
      compact
      label="Bracket Return Drain"
      prefix="$"
      sublabel="60d multi-size orders"
      themeMode={themeMode}
      tone="danger"
      toValue={6420}
    />
  </div>
);

export const SpriteIsolationMetrics: React.FC<{ readonly themeMode: ThemeMode }> = ({
  themeMode,
}) => (
  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
    <AnimatedMetric
      compact
      label="Secrets in Sprite Env"
      sublabel="All tokens held at gateway"
      suffix=" keys"
      themeMode={themeMode}
      tone="emerald"
      toValue={0}
    />
    <AnimatedMetric
      compact
      label="Tenant Isolation"
      sublabel="store_config.id = 1 SQLite"
      suffix=" store/VM"
      themeMode={themeMode}
      tone="emerald"
      toValue={1}
    />
  </div>
);

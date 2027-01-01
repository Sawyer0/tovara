import type React from "react";
import { STORY } from "../../data/story";
import { APP_COLORS } from "../../theme";
import { ShopifyIcon } from "./AppIcons";
import { SearchIcon } from "./ChromeIcons";

const NAV_ITEMS = ["Home", "Orders", "Products", "Customers", "Analytics"] as const;

export const ShopifySidebar: React.FC<{ readonly isWide: boolean }> = ({ isWide }) => {
  if (!isWide) {
    return (
      <aside
        style={{
          width: 68,
          backgroundColor: APP_COLORS.shopifyNav,
          padding: "20px 0",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 18,
          flexShrink: 0,
        }}
      >
        <ShopifyIcon size={28} />
        <div
          style={{
            width: 38,
            height: 38,
            borderRadius: 10,
            backgroundColor: "rgba(255,255,255,0.1)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <SearchIcon size={17} color="#D4D4D8" />
        </div>
        {NAV_ITEMS.map((item) => (
          <div
            key={item}
            style={{
              width: 38,
              height: 38,
              borderRadius: 10,
              backgroundColor: item === "Products" ? "rgba(255,255,255,0.18)" : "transparent",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              color: item === "Products" ? "#FFFFFF" : "#A1A1AA",
              fontSize: 13,
              fontWeight: 700,
            }}
          >
            {item.slice(0, 1)}
          </div>
        ))}
      </aside>
    );
  }

  return (
    <aside
      style={{
        width: 244,
        backgroundColor: APP_COLORS.shopifyNav,
        padding: "20px 14px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        flexShrink: 0,
        boxSizing: "border-box",
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            padding: "8px 10px",
            borderRadius: 10,
            backgroundColor: "rgba(255,255,255,0.08)",
          }}
        >
          <ShopifyIcon size={22} />
          <span style={{ fontSize: 14, fontWeight: 700, color: "#FFFFFF" }}>{STORY.store.name}</span>
        </div>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "8px 12px",
            borderRadius: 10,
            backgroundColor: "rgba(255,255,255,0.07)",
            color: "#A1A1AA",
            fontSize: 13,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <SearchIcon size={14} color="#A1A1AA" />
            <span>Search</span>
          </div>
          <span style={{ fontSize: 11, opacity: 0.7 }}>⌘K</span>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          {NAV_ITEMS.map((item) => {
            const active = item === "Products";
            return (
              <div
                key={item}
                style={{
                  padding: "9px 12px",
                  borderRadius: 10,
                  backgroundColor: active ? "rgba(255,255,255,0.16)" : "transparent",
                  color: active ? "#FFFFFF" : "#D4D4D8",
                  fontSize: 14,
                  fontWeight: active ? 700 : 500,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                }}
              >
                <span>{item}</span>
                {item === "Orders" ? (
                  <span style={{ padding: "1px 7px", borderRadius: 999, backgroundColor: "rgba(255,255,255,0.14)", fontSize: 11, fontVariantNumeric: "tabular-nums" }}>
                    12
                  </span>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>

      <div style={{ fontSize: 12, color: "#A1A1AA", paddingInline: 10 }}>
        Read-only sync active
      </div>
    </aside>
  );
};

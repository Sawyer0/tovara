import type React from "react";
import "./lib/fonts";
import { Compositions15 } from "./compositions/registry15";
import { Compositions30 } from "./compositions/registry30";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Compositions30 />
      <Compositions15 />
    </>
  );
};

import { defineConfig } from "@hey-api/openapi-ts";

export default defineConfig({
  input: "../backend/openapi.json",
  output: "src/api/generated",
  plugins: [
    "@hey-api/client-fetch",
    // Backend response schemas are named `<operationId>Response` (dto.md); the default
    // per-operation alias has the same name and the generator suffixes it with `2`.
    { name: "@hey-api/typescript", responses: { response: "{{name}}ResponseBody" } },
    {
      name: "zod",
      compatibilityVersion: "mini",
      responses: { name: "z{{name}}ResponseBody" },
    },
    "@tanstack/react-query",
    {
      name: "@hey-api/sdk",
      validator: "zod",
      responseStyle: "data",
      throwOnError: true,
    },
  ],
});

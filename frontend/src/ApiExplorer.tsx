import { useEffect, useState } from "react";
import type { ApiOperation } from "./types";

type Spec = { paths: Record<string, Record<string, { summary?: string; tags?: string[] }>> };

export function parseOperations(spec: Spec): ApiOperation[] {
  return Object.entries(spec.paths).flatMap(([path, methods]) =>
    Object.entries(methods).map(([method, detail]) => ({
      path, method: method.toUpperCase(), summary: detail.summary ?? "", tag: detail.tags?.[0] ?? "general",
    })));
}

export default function ApiExplorer() {
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [error, setError] = useState("");
  const [swagger, setSwagger] = useState(false);
  useEffect(() => {
    let disposed = false;
    fetch("/openapi.json").then(async (response) => {
      if (!response.ok) throw new Error(`OpenAPI request failed with ${response.status}`);
      return parseOperations(await response.json() as Spec);
    }).then((items) => { if (!disposed) setOperations(items); })
      .catch((failure: unknown) => { if (!disposed) setError(failure instanceof Error ? failure.message : "Could not load the spec."); });
    return () => { disposed = true; };
  }, []);
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / API</span>
      <h1>API Explorer</h1><p>Every operation in the live OpenAPI document, grouped by tag. Swagger UI is embedded below.</p></div>
    {error && <p className="error-line" role="alert">{error}</p>}
    <div className="operation-list">{operations.map((operation) =>
      <article className="card operation" key={`${operation.method} ${operation.path}`}>
        <span className={`method method-${operation.method.toLowerCase()}`}>{operation.method}</span>
        <code>{operation.path}</code><span className="tag">{operation.tag}</span>
        <p>{operation.summary}</p>
      </article>)}</div>
    <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger</button>
    {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
  </section>;
}

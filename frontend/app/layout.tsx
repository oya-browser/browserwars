// Shared metadata identifies the publisher and the benchmark in search results.
import "./globals.css";

export { reportMetadata as metadata } from "./discovery";

/** Declare the language once for the report and interactive controls. */
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}

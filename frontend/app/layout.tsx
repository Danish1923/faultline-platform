import './globals.css';
import type { Metadata } from 'next';
export const metadata: Metadata = { title: 'FAULTLINE | Investigation console', description: 'Software reliability investigation console' };
export default function Layout({children}: Readonly<{children: React.ReactNode}>) {
  return <html lang="en"><body>{children}</body></html>;
}

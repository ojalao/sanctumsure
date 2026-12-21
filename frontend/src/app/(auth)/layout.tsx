import Link from "next/link";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <main id="main" className="flex min-h-screen items-center justify-center bg-navy-50 px-4 py-12">
      <div className="w-full max-w-md">
        <Link href="/" className="mb-6 block text-center text-xl font-bold text-navy-900">{process.env.NEXT_PUBLIC_PRODUCT_NAME ?? "SanctumSure"}</Link>
        <div className="card">{children}</div>
      </div>
    </main>
  );
}

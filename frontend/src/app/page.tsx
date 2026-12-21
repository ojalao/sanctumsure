import Link from "next/link";

const PRODUCT = process.env.NEXT_PUBLIC_PRODUCT_NAME ?? "SanctumSure";

export default function Home() {
  return (
    <main id="main" className="min-h-screen bg-navy-900 text-white">
      <div className="mx-auto max-w-5xl px-6 py-20">
        <p className="text-sm font-semibold uppercase tracking-widest text-teal-300">{PRODUCT}</p>
        <h1 className="mt-4 text-4xl font-bold leading-tight sm:text-5xl">Simplifying Church Charity Registration, Governance and Annual Compliance.</h1>
        <p className="mt-6 max-w-2xl text-lg text-navy-100">
          The temporary exception from registration for many church charities in England and Wales ends on 31 March 2031.
          {" "}{PRODUCT} helps churches, denominations and advisers check their position, organise their records and prepare, step by step.
        </p>
        <div className="mt-10 flex flex-wrap gap-3">
          <Link href="/signup" className="btn bg-white text-navy-900 hover:bg-navy-100">Create a church account</Link>
          <Link href="/login" className="btn border border-white/40 text-white hover:bg-white/10">Sign in</Link>
        </div>
        <p className="mt-16 max-w-2xl text-xs text-navy-100/80">
          {PRODUCT} provides regulatory guidance to help you prepare. It is not legal advice, and it does not submit applications to the Charity Commission on your behalf.
        </p>
      </div>
    </main>
  );
}

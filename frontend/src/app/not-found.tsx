import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto mt-24 max-w-md px-4 text-center">
      <h1 className="text-xl font-semibold">Page not found</h1>
      <Link href="/" className="text-link hover:underline">
        Go to the dashboard
      </Link>
    </main>
  );
}

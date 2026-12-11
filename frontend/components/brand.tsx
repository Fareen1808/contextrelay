import Image from "next/image";
import Link from "next/link";

export function Brand({ size = 34 }: { size?: number }) {
  return (
    <Link href="/" className="brand">
      <Image src="/icon.svg" alt="" width={size} height={size} unoptimized/>
      <span>Context<span className="brand-accent">Relay</span></span>
    </Link>
  );
}

import Link from "next/link";
import { ArrowDown, ArrowRight, Braces, GitBranch, ShieldCheck, Sparkles } from "lucide-react";
import { Brand } from "@/components/brand";

export default function Landing() {
  return <div className="landing">
    <header className="landing-nav"><Brand/><Link href="/workspace" className="button secondary">Open workspace <ArrowRight size={16}/></Link></header>
    <main>
      <section className="hero">
        <div className="hero-orbit" aria-hidden="true"><span className="hero-spark"><Sparkles size={26}/></span></div>
        <p className="eyebrow"><span className="dot"/> PORTABLE CONTEXT FOR AI WORK</p>
        <h1>Switch your AI,<br/><em>not your context.</em></h1>
        <p className="hero-copy">Carry your decisions, constraints, and open questions into the next conversation. ContextRelay selects the history your next task needs and links each record to its source.</p>
        <Link className="button primary" href="/workspace">Launch workspace <ArrowRight size={17}/></Link>
      </section>
      <section className="transformation" aria-label="Example transformation">
        <div className="example"><div className="example-title"><span><GitBranch size={16}/> Conversation history</span><span className="label">BEFORE</span></div>
          <div className="thread"><p><b>User</b> Use Java 21 for the API.</p><p><b>Assistant</b> We could use PostgreSQL.</p><p><b>User</b> Switch to Java 17 for runner compatibility.</p><p><b>User</b> Require JWT for GET /api/releases.</p></div></div>
        <span className="transform-arrow"><ArrowRight size={20}/></span>
        <div className="example output"><div className="example-title"><span><Braces size={16}/> Portable context</span><span className="label">AFTER</span></div>
          <div className="thread"><p className="package-heading">## Continue implementing JWT authentication</p><p>• Java 17 is current. <small>[m3]</small></p><p>• GET /api/releases requires JWT. <small>[m4]</small></p><p>• Java 21 was superseded. <small>[m1]</small></p></div></div>
      </section>
      <section className="benefits" aria-label="Product features">
        <article><GitBranch/><h2>Decision history</h2><p>See what was confirmed, rejected, or replaced, with the original messages alongside it.</p></article>
        <article><ArrowDown/><h2>Choose your token budget</h2><p>Search by meaning, exact identifiers, or both. Review what fits before sharing it.</p></article>
        <article><ShieldCheck/><h2>Review before you share</h2><p>Run locally, redact common credentials, and decide whether to send transcript chunks to an external provider.</p></article>
      </section>
    </main>
    <footer className="landing-footer"><Brand size={24}/><span>Built for the next conversation.</span></footer>
  </div>;
}

import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { BookOpenText, Cog, HelpCircle, Home, MessageCircleQuestion, Wrench, ScrollText } from "lucide-react";
import Modal from "./Modal";

const NAV = [
  { to: "/", label: "Home", short: "Home", Icon: Home, end: true },
  { to: "/ask", label: "Ask for Help", short: "Ask", Icon: MessageCircleQuestion },
  { to: "/machines", label: "My Machines", short: "Machines", Icon: Cog },
  { to: "/guides", label: "Maintenance Guides", short: "Guides", Icon: BookOpenText },
  { to: "/history", label: "Repair History", short: "History", Icon: ScrollText },
];

export default function Layout() {
  const [help, setHelp] = useState(false);
  const link = ({ isActive }) =>
    `flex items-center gap-2 rounded-xl px-2.5 min-h-[48px] text-[15px] font-semibold whitespace-nowrap ${isActive ? "bg-brand-tint text-brand-dark" : "text-ink-soft hover:bg-white"}`;
  return (
    <div className="min-h-screen pb-24 xl:pb-0">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-white focus:p-3">Skip to content</a>
      <header className="border-b border-line bg-paper/95 sticky top-0 z-30">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 flex items-center justify-between gap-4 min-h-[68px]">
          <NavLink to="/" className="flex items-center gap-2 font-bold text-lg sm:text-xl whitespace-nowrap">
            <span className="grid place-items-center h-10 w-10 rounded-xl bg-brand text-white"><Wrench size={22} aria-hidden="true" /></span>
            <span className="hidden min-[430px]:inline">Maintenance Mate</span>
          </NavLink>
          <nav aria-label="Main" className="hidden xl:flex gap-0.5">
            {NAV.map(({ to, label, Icon, end }) => <NavLink key={to} to={to} end={end} className={link}><Icon size={18} className="shrink-0 hidden 2xl:block" aria-hidden="true" />{label}</NavLink>)}
          </nav>
          <button onClick={() => setHelp(true)} className="btn-quiet whitespace-nowrap shrink-0"><HelpCircle size={20} aria-hidden="true" /> <span className="hidden sm:inline">Need help?</span><span className="sm:hidden">Help</span></button>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-6xl px-4 sm:px-6 py-8"><Outlet /></main>
      <nav aria-label="Main" className="xl:hidden fixed bottom-0 inset-x-0 z-30 bg-white border-t border-line grid grid-cols-5">
        {NAV.map(({ to, label, short, Icon, end }) => (
          <NavLink key={to} to={to} end={end}
            className={({ isActive }) => `flex flex-col items-center justify-center gap-1 min-h-[64px] text-[12px] font-semibold ${isActive ? "text-brand-dark" : "text-ink-soft"}`}>
            <Icon size={22} aria-hidden="true" /><span aria-label={label}>{short}</span>
          </NavLink>
        ))}
      </nav>
      {help && (
        <Modal title="How to use Maintenance Mate" onClose={() => setHelp(false)}>
          <ol className="list-decimal pl-5 space-y-3">
            <li>Go to <b>Home</b> or <b>Ask for Help</b> and describe the problem in your own words.</li>
            <li>Read <b>Safety first</b> before you touch the machine.</li>
            <li>Work through <b>What to check next</b> in order. Tap a source to see the original manual page.</li>
            <li>If the app says it can’t find the answer, it will tell you. Ask your supervisor instead of guessing.</li>
          </ol>
          <p className="mt-4 text-ink-soft">Maintenance Mate only shares what is written in your maintenance documents. It does not replace your site’s safety rules or a qualified engineer.</p>
        </Modal>
      )}
    </div>
  );
}

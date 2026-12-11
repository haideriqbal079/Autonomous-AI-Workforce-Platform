import { Settings as SettingsIcon } from "lucide-react";

export default function SettingsPage() {
  return (
    <section className="panel coming-soon">
      <div>
        <SettingsIcon size={30} />
      </div>
      <h2 className="text-2xl font-bold text-slate-50">System Settings</h2>
      <p className="text-slate-500 text-sm">Platform configuration and operational settings coming soon.</p>
      <button className="primary-btn">Back to dashboard</button>
    </section>
  );
}

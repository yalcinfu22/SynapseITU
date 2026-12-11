
import type { Metadata } from "next";
import { NotificationProvider } from "@/components/notification-navigation";
import { AuthProvider } from "@/components/auth-provider";
import { LanguageProvider } from "@/i18n/language-provider";
import { CurrentUserShell } from "@/components/layout/app-shell";
import "./globals.css";

export const metadata: Metadata = {
  title: "SynapseITU",
  description:
    "Connecting students with academic and research opportunities.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="tr" className="h-full antialiased">
      <body className="min-h-full">
        <LanguageProvider>
          <AuthProvider>
            <NotificationProvider>
              <CurrentUserShell>{children}</CurrentUserShell>
            </NotificationProvider>
          </AuthProvider>
        </LanguageProvider>
      </body>
    </html>
  );
}

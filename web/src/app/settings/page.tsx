"use client";
import { useI18n } from "@/components/i18n-provider";
import { PageHeading } from "@/components/feedback";
import { Badge } from "@/components/ui/badge";
import { API_URL, USE_MOCKS } from "@/lib/api/client";
import { LocaleSelect } from "@/components/locale-select";
export default function Page() {
  const { t } = useI18n();
  return (
    <>
      <PageHeading
        title={t.settings.title}
        description={t.settings.subtitle}
      />
      <div className="settings-layout">
        <section className="panel settings-panel">
          <h2>{t.settings.connection}</h2>
          <dl>
            <div>
              <dt>{t.settings.mode}</dt>
              <dd>
                <Badge tone={USE_MOCKS ? "warning" : "info"}>
                  {USE_MOCKS ? t.settings.mock : t.settings.live}
                </Badge>
              </dd>
            </div>
            <div>
              <dt>{t.settings.api}</dt>
              <dd>
                <code>{API_URL}</code>
              </dd>
            </div>
          </dl>
          <h2>{t.settings.theme}</h2>
          <p className="muted">{t.settings.themeHint}</p>
          <h2>{t.settings.locale}</h2>
          <LocaleSelect />
          <p className="muted">{t.settings.localeHint}</p>
          <p className="glyph-sample" lang="kk">
            {t.settings.glyphs}
          </p>
        </section>
        <div className="settings-notes">
          <section className="panel">
            <h2>{t.settings.security}</h2>
            <p className="muted">{t.settings.securityHint}</p>
          </section>
          <section className="panel">
            <h2>{t.settings.hosted}</h2>
            <p className="muted">{t.settings.hostedHint}</p>
          </section>
        </div>
      </div>
    </>
  );
}

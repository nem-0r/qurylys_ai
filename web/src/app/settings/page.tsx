import { PageHeading } from "@/components/feedback";
import { Badge } from "@/components/ui/badge";
import { API_URL, USE_MOCKS } from "@/lib/api/client";
import { ru } from "@/lib/i18n";
export default function Page() {
  return (
    <>
      <PageHeading
        title={ru.settings.title}
        description={ru.settings.subtitle}
      />
      <div className="settings-layout">
        <section className="panel settings-panel">
          <h2>{ru.settings.connection}</h2>
          <dl>
            <div>
              <dt>{ru.settings.mode}</dt>
              <dd>
                <Badge tone={USE_MOCKS ? "warning" : "info"}>
                  {USE_MOCKS ? ru.settings.mock : ru.settings.live}
                </Badge>
              </dd>
            </div>
            <div>
              <dt>{ru.settings.api}</dt>
              <dd>
                <code>{API_URL}</code>
              </dd>
            </div>
          </dl>
          <h2>{ru.settings.theme}</h2>
          <p className="muted">{ru.settings.themeHint}</p>
          <h2>{ru.settings.locale}</h2>
          <p className="muted">{ru.settings.localeHint}</p>
          <p className="glyph-sample" lang="kk">
            {ru.settings.glyphs}
          </p>
        </section>
        <div className="settings-notes">
          <section className="panel">
            <h2>{ru.settings.security}</h2>
            <p className="muted">{ru.settings.securityHint}</p>
          </section>
          <section className="panel">
            <h2>{ru.settings.hosted}</h2>
            <p className="muted">{ru.settings.hostedHint}</p>
          </section>
        </div>
      </div>
    </>
  );
}

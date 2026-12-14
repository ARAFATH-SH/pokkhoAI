import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { adminLogin } from "@/app/admin/actions";
import { AuthLayout } from "@/components/AuthLayout";
import { Field } from "@/components/Field";
import { Icon } from "@/components/Icon";
import { MockLoginForm } from "@/components/MockLoginForm";
import { PasswordField } from "@/components/PasswordField";
import { dictionaries, titleFor } from "@/lib/i18n";
import { getLanguage } from "@/lib/language";
import { getSession, readyDestination } from "@/lib/session";

export async function generateMetadata(): Promise<Metadata> {
  return { title: titleFor(await getLanguage(), "adminLogin") };
}

/** Sign-in for platform admins (no sign-up; admin accounts are created on the server). */
export default async function AdminLoginPage() {
  const destination = await readyDestination(await getSession());
  if (destination) redirect(destination);

  const language = await getLanguage();
  const copy = dictionaries[language].admin;
  const lawyer = dictionaries[language].lawyer;
  const common = dictionaries[language].common;

  return (
    <AuthLayout type="lawyer" language={language}>
      <span className="eyebrow">{copy.portal}</span>
      <h2>{copy.loginTitle}</h2>
      <p className="form-intro">{copy.loginIntro}</p>
      <MockLoginForm
        action={adminLogin}
        notices={{ NOT_CONFIGURED: common.mockDisabled, INVALID: common.loginInvalid, UNAVAILABLE: common.loginUnavailable }}
        wakingText={common.serverWaking}
      >
        <Field label={copy.email} icon="mail">
          <input type="email" name="email" aria-label={copy.email} autoComplete="username" required />
        </Field>
        <PasswordField
          label={copy.password}
          ariaLabel={copy.password}
          defaultValue=""
          showLabel={lawyer.showPassword}
          hideLabel={lawyer.hidePassword}
        />
        <button className="primary-button" type="submit">
          {copy.signIn}
          <Icon name="arrow" size={19} />
        </button>
      </MockLoginForm>
    </AuthLayout>
  );
}

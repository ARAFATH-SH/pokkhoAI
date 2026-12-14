import { initials } from "@/lib/initials";

/** Photo from an authorized API URL, or initials when there is none. */
export function Avatar({ name, src, size = 35 }: { name: string; src: string | null; size?: number }) {
  if (!src) {
    return (
      <span className="avatar" style={{ width: size, height: size }}>
        {initials(name)}
      </span>
    );
  }
  // A plain <img>: the photo comes from a cookie-authorized API route, which next/image's optimizer cannot fetch.
  // eslint-disable-next-line @next/next/no-img-element
  return <img className="avatar avatar-photo" src={src} alt="" width={size} height={size} />;
}

export function lawyerPhotoUrl(photoId: string | null, size: 96 | 512 = 96): string | null {
  return photoId ? `/api/v1/lawyer/profile/photo?size=${size}&v=${encodeURIComponent(photoId)}` : null;
}

/** A lawyer on the client's case, through the same-origin /api/v1 proxy (authorized per case by the backend). */
export function caseLawyerPhotoUrl(
  caseId: string,
  lawyerId: string,
  photoId: string | null,
  size: 96 | 512 = 96,
): string | null {
  if (!photoId) return null;
  const path = `/api/v1/client/cases/${encodeURIComponent(caseId)}/lawyers/${encodeURIComponent(lawyerId)}/photo`;
  return `${path}?size=${size}&v=${encodeURIComponent(photoId)}`;
}

export function clientLawyerPhotoUrl(caseId: string, photoId: string | null, size: 96 | 512 = 96): string | null {
  return photoId
    ? `/api/v1/client/cases/${encodeURIComponent(caseId)}/lawyer/photo?size=${size}&v=${encodeURIComponent(photoId)}`
    : null;
}

/** Look at a resume file before it is sent, so a wrong one costs no waiting. The backend checks everything again. */

const MAX_MB = 4; // Vercel lets no larger request through
const TOO_LARGE = `This file is too large. Please upload a resume of at most ${MAX_MB} MB.`;
const WRONG_TYPE = "I can only read a PDF or a Word file that ends with .docx. Please save your resume as one of these.";
const NOT_READABLE = "I cannot open this file. Please choose it again.";

const PDF = "%PDF-"; // some programs write a few bytes before it
const ZIP = "PK\x03\x04"; // a .docx is a zip file inside
const LOCKED = "\xd0\xcf\x11\xe0"; // a .docx with a password. The backend explains that. An old .doc begins the same way
export const FILE_TYPES = ".pdf,.docx";

/** Return the words for the visitor, or null when the file may be sent. */
export async function problemWith(file: File) {
  if (file.size > MAX_MB * 1024 * 1024) return TOO_LARGE;
  const start = await firstLetters(file);
  if (start === null) return NOT_READABLE;
  const isWord = file.name.toLowerCase().endsWith(".docx") && (start.startsWith(ZIP) || start.startsWith(LOCKED));
  return isWord || start.includes(PDF) ? null : WRONG_TYPE;
}

async function firstLetters(file: File) {
  try {
    return String.fromCharCode(...new Uint8Array(await file.slice(0, 1024).arrayBuffer()));
  } catch {
    return null;
  }
}

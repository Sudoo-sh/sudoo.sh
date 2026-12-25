/** Refusals of the API the web app words itself, by their problem code (web/src/api/client.ts): the server's own text is
 *  English. */
const en = {
  copy_unfinished:
    "This copy of production is not finished, so it cannot become a production instance. Refresh it from production first, or delete it.",
};

const ar: typeof en = {
  copy_unfinished:
    "هذه النسخة من الإنتاج غير مكتملة، ولذلك لا يمكن أن تصبح بيئة إنتاج. حدّثها من الإنتاج أولًا أو احذفها.",
};

export default { en, ar };

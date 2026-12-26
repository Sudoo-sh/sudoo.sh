/** Refusals of the API the web app words itself, by their problem code (web/src/api/client.ts): the server's own text is
 *  English. */
const en = {
  copy_unfinished:
    "This copy of production is not finished, so it cannot become a production instance. Refresh or rebuild it from production first, or delete it.",
  stage_not_allowed:
    "Your role cannot change the stage of this instance: this needs the right to manage the project. Ask an administrator.",
};

const ar: typeof en = {
  copy_unfinished:
    "هذه النسخة من الإنتاج غير مكتملة، ولذلك لا يمكن أن تصبح بيئة إنتاج. حدّثها أو أعد بناءها من الإنتاج أولًا أو احذفها.",
  stage_not_allowed: "لا يمكن لدورك تغيير مرحلة هذه البيئة: يتطلب ذلك صلاحية إدارة المشروع. اطلب ذلك من أحد المسؤولين.",
};

export default { en, ar };

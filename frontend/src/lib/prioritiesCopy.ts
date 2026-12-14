/**
 * Bangla and English copy for the lawyer's Today / Priorities workspace and the
 * notification bell. Reason and action codes come from the backend
 * (app/priorities/schemas.py); every code has a label in both languages.
 */

import type { Language } from "@/lib/i18n";

type ReasonCode =
  | "hearing_soon"
  | "deadline_overdue"
  | "deadline_soon"
  | "facts_to_confirm"
  | "documents_failed"
  | "documents_processing"
  | "analysis_missing"
  | "analysis_outdated"
  | "strategy_missing"
  | "strategy_outdated"
  | "open_tasks"
  | "client_not_updated"
  | "inactive";

type ActionCode =
  | "review_deadlines"
  | "retry_documents"
  | "confirm_facts"
  | "run_analysis"
  | "run_strategy"
  | "review_tasks"
  | "update_client"
  | "check_documents"
  | "set_hearing_date"
  | "prepare_hearing"
  | "open_matter";

const en = {
  title: "Today / Priorities",
  subtitle: "Hearings, deadlines and preparation gaps across your active cases.",
  scoreNote: "Order comes from a fixed points rule (no AI). Each chip shows why a case is here.",
  hearings: "Upcoming hearings",
  hearingsSub: "Lawyer-confirmed dates only.",
  today: "Today",
  tomorrow: "Tomorrow",
  thisWeek: "This week",
  month: "Month",
  noHearings: "No confirmed hearings in this period.",
  prevMonth: "Previous month",
  nextMonth: "Next month",
  priorities: "Priority list",
  prioritiesSub: "One row per active case, most urgent first.",
  noCases: "No active cases match these filters.",
  urgent: "Urgent",
  points: "{points} pts",
  nextHearing: "Next hearing",
  noHearingSet: "No hearing date set",
  deadlines: "Deadlines",
  deadlinesSub: "Court-order deadlines and dated tasks. Overdue in red.",
  noDeadlines: "No open deadlines.",
  daysLeft: "{days} days left",
  dueToday: "Due today",
  overdueBy: "Overdue by {days} days",
  drafts: "Dates found in court orders (drafts)",
  draftsSub: "Found by text matching, not confirmed. Confirm what is due or dismiss. Never a limitation period.",
  draftTitle: "Date in the court order: confirm what is due",
  confirm: "Confirm",
  dismiss: "Dismiss",
  markDone: "Done",
  addDeadline: "Add deadline",
  deadlineTitle: "Court direction",
  tasks: "Tasks",
  tasksSub: "From hearing reassessments and your own tasks.",
  noTasks: "No open tasks.",
  addTask: "Add task",
  addTaskHere: "Add a task to this case",
  taskTitle: "Task",
  taskDescription: "Details (optional)",
  taskFilters: "Task filters",
  taskStatus: "Status",
  allCases: "All cases",
  statusOpen: "Open",
  statusDone: "Done",
  dueAny: "Any due date",
  dueWeek: "Due this week",
  dueOverdue: "Overdue",
  showDone: "Show done",
  openCount: "{count} open",
  doneSection: "Done ({count})",
  noTaskGroups: "No tasks match these filters.",
  sourceReassessment: "Reassessment {number}",
  hearingOn: "hearing {date}",
  due: "Due {date}",
  nextHearingIn: (n: number | null) =>
    n === null ? "No hearing date set" : n === 0 ? "Hearing today" : n === 1 ? "Hearing tomorrow"
      : `Next hearing in ${n} days`,
  dueDate: "Due date",
  case: "Case",
  undo: "Undo",
  fromReassessment: "From reassessment",
  manual: "Manual",
  filters: "Filters",
  allCourts: "All courts",
  allTypes: "All case types",
  allClients: "All clients",
  urgentOnly: "Urgent only",
  search: "Case number or title",
  apply: "Apply",
  clear: "Clear",
  notifications: "Notifications",
  noNotifications: "No notifications yet.",
  markAllRead: "Mark all read",
  unread: "{count} unread",
  digestTitle: "Today's priorities",
  digestBody:
    "{today} hearing(s) today, {tomorrow} tomorrow, {soon} deadline(s) within 3 days, {overdue} overdue.",
  openToday: "Open Today",
  actionFailed: "That change could not be saved. Try again.",
  reasons: {
    hearing_soon: (n: number | null) =>
      n === 0 ? "Hearing today" : n === 1 ? "Hearing tomorrow" : `Hearing in ${n} days`,
    deadline_overdue: (n: number | null) => `${n} deadline(s) overdue`,
    deadline_soon: (n: number | null) => (n === 0 ? "Deadline today" : `Deadline in ${n} days`),
    facts_to_confirm: (n: number | null) => `${n} facts to confirm`,
    documents_failed: (n: number | null) => `${n} document(s) failed`,
    documents_processing: (n: number | null) => `${n} document(s) processing`,
    analysis_missing: () => "No analysis yet",
    analysis_outdated: () => "Analysis outdated",
    strategy_missing: () => "No strategy yet",
    strategy_outdated: () => "Strategy outdated",
    open_tasks: (n: number | null) => `${n} open task(s)`,
    client_not_updated: () => "Client not updated since last hearing",
    inactive: (n: number | null) => `No activity for ${n} days`,
  } satisfies Record<ReasonCode, (n: number | null) => string>,
  actions: {
    review_deadlines: "Review deadlines",
    retry_documents: "Retry documents",
    confirm_facts: "Confirm facts",
    run_analysis: "Run analysis",
    run_strategy: "Update strategy",
    review_tasks: "Review tasks",
    update_client: "Update client",
    check_documents: "Check documents",
    set_hearing_date: "Set hearing date",
    prepare_hearing: "Prepare hearing",
    open_matter: "Open matter",
  } satisfies Record<ActionCode, string>,
};

const bnDigits = (n: number | null) => (n ?? 0).toLocaleString("bn-BD");

const bn: typeof en = {
  title: "আজকের কাজ / অগ্রাধিকার",
  subtitle: "আপনার চলমান মামলাগুলোর শুনানি, সময়সীমা ও প্রস্তুতির ঘাটতি এক জায়গায়।",
  scoreNote: "ক্রম একটি নির্দিষ্ট পয়েন্ট নিয়মে ঠিক হয় (এআই নয়)। প্রতিটি চিপ কারণ দেখায়।",
  hearings: "আসন্ন শুনানি",
  hearingsSub: "শুধু আইনজীবীর নিশ্চিত করা তারিখ।",
  today: "আজ",
  tomorrow: "আগামীকাল",
  thisWeek: "এই সপ্তাহ",
  month: "মাস",
  noHearings: "এই সময়ে কোনো নিশ্চিত শুনানি নেই।",
  prevMonth: "আগের মাস",
  nextMonth: "পরের মাস",
  priorities: "অগ্রাধিকার তালিকা",
  prioritiesSub: "প্রতিটি চলমান মামলার এক সারি, সবচেয়ে জরুরি আগে।",
  noCases: "এই ফিল্টারে কোনো চলমান মামলা নেই।",
  urgent: "জরুরি",
  points: "{points} পয়েন্ট",
  nextHearing: "পরবর্তী শুনানি",
  noHearingSet: "শুনানির তারিখ ঠিক হয়নি",
  deadlines: "সময়সীমা",
  deadlinesSub: "আদালতের আদেশের সময়সীমা ও তারিখযুক্ত কাজ। মেয়াদোত্তীর্ণ লাল রঙে।",
  noDeadlines: "কোনো খোলা সময়সীমা নেই।",
  daysLeft: "আর {days} দিন",
  dueToday: "আজই শেষ দিন",
  overdueBy: "{days} দিন পেরিয়ে গেছে",
  drafts: "আদালতের আদেশে পাওয়া তারিখ (খসড়া)",
  draftsSub: "লেখা মিলিয়ে পাওয়া, নিশ্চিত নয়। কী জমা দিতে হবে তা নিশ্চিত করুন বা বাদ দিন। এটি তামাদির মেয়াদ নয়।",
  draftTitle: "আদালতের আদেশে উল্লিখিত তারিখ: কী জমা দিতে হবে নিশ্চিত করুন",
  confirm: "নিশ্চিত করুন",
  dismiss: "বাদ দিন",
  markDone: "সম্পন্ন",
  addDeadline: "সময়সীমা যোগ করুন",
  deadlineTitle: "আদালতের নির্দেশ",
  tasks: "কাজের তালিকা",
  tasksSub: "শুনানি-পরবর্তী পুনর্মূল্যায়ন ও আপনার নিজের কাজ।",
  noTasks: "কোনো খোলা কাজ নেই।",
  addTask: "কাজ যোগ করুন",
  addTaskHere: "এই মামলায় কাজ যোগ করুন",
  taskTitle: "কাজ",
  taskDescription: "বিস্তারিত (ঐচ্ছিক)",
  taskFilters: "কাজের ফিল্টার",
  taskStatus: "অবস্থা",
  allCases: "সব মামলা",
  statusOpen: "বাকি",
  statusDone: "সম্পন্ন",
  dueAny: "যেকোনো শেষ তারিখ",
  dueWeek: "এই সপ্তাহে শেষ",
  dueOverdue: "মেয়াদোত্তীর্ণ",
  showDone: "সম্পন্নগুলোও দেখান",
  openCount: "{count}টি বাকি",
  doneSection: "সম্পন্ন ({count})",
  noTaskGroups: "এই ফিল্টারে কোনো কাজ নেই।",
  sourceReassessment: "পুনর্মূল্যায়ন {number}",
  hearingOn: "শুনানি {date}",
  due: "শেষ তারিখ {date}",
  nextHearingIn: (n) =>
    n === null ? "শুনানির তারিখ ঠিক হয়নি" : n === 0 ? "আজ শুনানি" : n === 1 ? "আগামীকাল শুনানি"
      : `${bnDigits(n)} দিন পর পরবর্তী শুনানি`,
  dueDate: "শেষ তারিখ",
  case: "মামলা",
  undo: "ফিরিয়ে নিন",
  fromReassessment: "পুনর্মূল্যায়ন থেকে",
  manual: "নিজে যোগ করা",
  filters: "ফিল্টার",
  allCourts: "সব আদালত",
  allTypes: "সব মামলার ধরন",
  allClients: "সব মক্কেল",
  urgentOnly: "শুধু জরুরি",
  search: "মামলা নম্বর বা শিরোনাম",
  apply: "প্রয়োগ করুন",
  clear: "মুছুন",
  notifications: "নোটিফিকেশন",
  noNotifications: "এখনো কোনো নোটিফিকেশন নেই।",
  markAllRead: "সব পড়া হয়েছে",
  unread: "{count}টি অপঠিত",
  digestTitle: "আজকের অগ্রাধিকার",
  digestBody:
    "আজ {today}টি শুনানি, আগামীকাল {tomorrow}টি, ৩ দিনের মধ্যে {soon}টি সময়সীমা, মেয়াদোত্তীর্ণ {overdue}টি।",
  openToday: "আজকের কাজ খুলুন",
  actionFailed: "পরিবর্তনটি সংরক্ষণ করা যায়নি। আবার চেষ্টা করুন।",
  reasons: {
    hearing_soon: (n) => (n === 0 ? "আজ শুনানি" : n === 1 ? "আগামীকাল শুনানি" : `${bnDigits(n)} দিন পর শুনানি`),
    deadline_overdue: (n) => `${bnDigits(n)}টি সময়সীমা পেরিয়ে গেছে`,
    deadline_soon: (n) => (n === 0 ? "আজ সময়সীমা" : `${bnDigits(n)} দিন পর সময়সীমা`),
    facts_to_confirm: (n) => `${bnDigits(n)}টি তথ্য নিশ্চিত করা বাকি`,
    documents_failed: (n) => `${bnDigits(n)}টি নথি প্রক্রিয়া ব্যর্থ`,
    documents_processing: (n) => `${bnDigits(n)}টি নথি প্রক্রিয়াধীন`,
    analysis_missing: () => "বিশ্লেষণ হয়নি",
    analysis_outdated: () => "বিশ্লেষণ পুরোনো",
    strategy_missing: () => "কৌশল তৈরি হয়নি",
    strategy_outdated: () => "কৌশল পুরোনো",
    open_tasks: (n) => `${bnDigits(n)}টি কাজ বাকি`,
    client_not_updated: () => "শেষ শুনানির পর মক্কেলকে জানানো হয়নি",
    inactive: (n) => `${bnDigits(n)} দিন কোনো কার্যক্রম নেই`,
  },
  actions: {
    review_deadlines: "সময়সীমা দেখুন",
    retry_documents: "নথি আবার চেষ্টা করুন",
    confirm_facts: "তথ্য নিশ্চিত করুন",
    run_analysis: "বিশ্লেষণ চালান",
    run_strategy: "কৌশল হালনাগাদ করুন",
    review_tasks: "কাজ দেখুন",
    update_client: "মক্কেলকে জানান",
    check_documents: "নথি দেখুন",
    set_hearing_date: "শুনানির তারিখ দিন",
    prepare_hearing: "শুনানির প্রস্তুতি",
    open_matter: "মামলা খুলুন",
  },
};

export const prioritiesCopy: Record<Language, typeof en> = { en, bn };
export type { ActionCode, ReasonCode };

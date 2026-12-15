from models import ConceptNode, Exercise, StudentProgress

MASTERY_THRESHOLD = 0.7

# 1. הגדרת גרף הידע (DAG) - סדר התלויות בין מושגי היסוד
KNOWLEDGE_GRAPH: dict[str, ConceptNode] = {
    "base_case": ConceptNode(
        id="base_case",
        title="תנאי עצירה ברקורסיה",
        description="הגדרת מקרה בסיס מפורש שמונע רקורסיה אינסופית ומחזיר ערך התחלתי.",
        prerequisites=[],
    ),
    "recursive_step": ConceptNode(
        id="recursive_step",
        title="צעד רקורסיבי והתקדמות",
        description="פירוק הבעיה לתת-בעיה קטנה יותר והחזרת תוצאת הקריאה הרקורסיבית.",
        prerequisites=["base_case"],
    ),
    "call_tree": ConceptNode(
        id="call_tree",
        title="עץ קריאות רקורסיבי",
        description="מעקב אחרי קריאות מרובות (הסתעפות) וחיבור תוצאות מתתי-בעיות.",
        prerequisites=["recursive_step"],
    ),
    "tree_traversal": ConceptNode(
        id="tree_traversal",
        title="סריקת עצים בינאריים",
        description="מעבר רקורסיבי על צמתי עץ בינארי (Pre-order, In-order, Post-order) וטיפול ב-None.",
        prerequisites=["call_tree"],
    ),
    "bst_search": ConceptNode(
        id="bst_search",
        title="חיפוש בעץ חיפוש בינארי - BST",
        description="ניצול תכונת הסדר בעץ חיפוש בינארי לחיפוש יעיל בתת-העץ השמאלי או הימני.",
        prerequisites=["tree_traversal"],
    ),
}

# 2. מאגר התרגילים מדורג לפי צומת ידע ורמת קושי
EXERCISES: list[Exercise] = [
    # --- base_case ---
    Exercise(
        id="ex_base_1",
        concept_id="base_case",
        difficulty=1,
        title="ספירה לאחור - Countdown",
        prompt="כתבו פונקציה רקורסיבית `countdown(n)` שמדפיסה את המספרים מ-`n` ועד 1, וכאשר מגיעה ל-0 מדפיסה `'סיום!'` ועוצרת.",
        starter_code="def countdown(n):\n    print(n)\n    countdown(n - 1)",
    ),
    Exercise(
        id="ex_base_2",
        concept_id="base_case",
        difficulty=2,
        title="חישוב עצרת - Factorial",
        prompt="השלימו את הפונקציה `factorial(n)` שמחשבת את העצרת של `n` (`n!`) עבור מספר שלם אי-שלילי `n`.",
        starter_code="def factorial(n):\n    return n * factorial(n - 1)",
    ),
    # --- recursive_step ---
    Exercise(
        id="ex_step_1",
        concept_id="recursive_step",
        difficulty=1,
        title="סכום איברי רשימה",
        prompt="כתבו פונקציה רקורסיבית `sum_list(nums)` שמחזירה את סכום כל המספרים ברשימה `nums`.",
        starter_code="def sum_list(nums):\n    if not nums:\n        return 0\n    # השלימו את הצעד הרקורסיבי",
    ),
    Exercise(
        id="ex_step_2",
        concept_id="recursive_step",
        difficulty=2,
        title="חזקה של מספר - Power",
        prompt="כתבו פונקציה רקורסיבית `power(base, exp)` שמחשבת `base` בחזקת `exp` (עבור `exp >= 0`).",
        starter_code="def power(base, exp):\n    if exp == 0:\n        return 1\n    power(base, exp - 1)",
    ),
    # --- call_tree ---
    Exercise(
        id="ex_tree_call_1",
        concept_id="call_tree",
        difficulty=2,
        title="סדרת פיבונאצ'י - Fibonacci",
        prompt="כתבו פונקציה רקורסיבית `fib(n)` שמחזירה את האיבר ה-`n` בסדרת פיבונאצ'י (כאשר `fib(0)=0` ו-`fib(1)=1`).",
        starter_code="def fib(n):\n    if n <= 1:\n        return n\n    # השלימו את הקריאות הרקורסיביות",
    ),
    Exercise(
        id="ex_tree_call_2",
        concept_id="call_tree",
        difficulty=3,
        title="מספר דרכים לעלות במדרגות",
        prompt="סטודנט יכול לעלות בכל צעד 1 או 2 מדרגות. כתבו פונקציה `climb_stairs(n)` שמחזירה בכמה דרכים שונות ניתן לעלות `n` מדרגות.",
        starter_code="def climb_stairs(n):\n    pass",
    ),
    # --- tree_traversal ---
    Exercise(
        id="ex_trav_1",
        concept_id="tree_traversal",
        difficulty=2,
        title="ספירת צמתים בעץ בינארי",
        prompt="נתון צומת `root` של עץ בינארי (עם תכונות `val`, `left`, `right`). כתבו פונקציה `count_nodes(root)` שמחזירה את מספר הצמתים הכולל בעץ.",
        starter_code="def count_nodes(root):\n    # טפלו במקרה שהעץ ריק ובספירת תתי-העצים\n    pass",
    ),
    Exercise(
        id="ex_trav_2",
        concept_id="tree_traversal",
        difficulty=3,
        title="חישוב גובה של עץ בינארי",
        prompt="כתבו פונקציה `tree_height(root)` שמחזירה את גובה העץ הבינארי (עץ ריק הוא מגובה 0).",
        starter_code="def tree_height(root):\n    if root is None:\n        return 0\n    pass",
    ),
    # --- bst_search ---
    Exercise(
        id="ex_bst_1",
        concept_id="bst_search",
        difficulty=2,
        title="חיפוש ערך בעץ חיפוש בינארי - BST",
        prompt="נתון שורש `root` של עץ חיפוש בינארי וערך `target`. החזירו את הצומת שערכו `target`, או `None` אם אינו קיים.",
        starter_code="def search_bst(root, target):\n    if root is None or root.val == target:\n        return root\n    if target < root.val:\n        search_bst(root.left, target)\n    else:\n        search_bst(root.right, target)",
    ),
    Exercise(
        id="ex_bst_2",
        concept_id="bst_search",
        difficulty=3,
        title="מציאת הערך המינימלי ב-BST",
        prompt="כתבו פונקציה רקורסיבית `find_min_bst(root)` שמחזירה את הערך הקטן ביותר בעץ חיפוש בינארי לא ריק.",
        starter_code="def find_min_bst(root):\n    pass",
    ),
]


# מחפש תרגיל לפי המזהה שלו. אם אין מזהה או שהתרגיל לא נמצא, מחזיר None.
# מחפש תרגיל לפי המזהה שלו. אם אין מזהה או שהתרגיל לא נמצא, מחזיר None.
def get_exercise_by_id(exercise_id: str | None) -> Exercise | None:
    if not exercise_id:
        return None
    for ex in EXERCISES:
        if ex.id == exercise_id:
            return ex
    return None


# בודק אם מותר לתרגל נושא: כל הנושאים שצריך לדעת לפניו כבר עברו את סף השליטה.
# בודק אם מותר לתרגל נושא: כל הנושאים שצריך לדעת לפניו כבר עברו את סף השליטה.
def is_concept_unlocked(concept_id: str, progress: StudentProgress) -> bool:
    node = KNOWLEDGE_GRAPH.get(concept_id)
    if not node:
        return False
    return all(progress.mastery.get(prereq, 0.0) >= MASTERY_THRESHOLD for prereq in node.prerequisites)


# בוחר את התרגיל הבא לפי הפער האחרון, סדר הנושאים, ורמת השליטה.
# בוחר את התרגיל הבא לפי הפער האחרון, סדר הנושאים, ורמת השליטה.
def recommend_next_exercise(progress: StudentProgress, weak_concept_id: str | None = None) -> Exercise:
    """
    בוחר את התרגיל הבא עבור הסטודנט לפי גרף הידע, רמת השליטה ופער הידע האחרון שזוהה.
    """
    target_concept_id: str | None = None

    # 1. אם זוהה פער במושג ספציפי והשליטה בו עדיין מתחת לסף - נתרגל אותו לחיזוק
    if weak_concept_id and weak_concept_id in KNOWLEDGE_GRAPH:
        if progress.mastery.get(weak_concept_id, 0.0) < MASTERY_THRESHOLD:
            target_concept_id = weak_concept_id

    # 2. אחרת, נחפש בגרף הידע את הצומת הראשון שפתוח לתרגול ועדיין לא הגיע לשליטה מלאה
    if not target_concept_id:
        for concept_id in KNOWLEDGE_GRAPH:
            if is_concept_unlocked(concept_id, progress) and progress.mastery.get(concept_id, 0.0) < MASTERY_THRESHOLD:
                target_concept_id = concept_id
                break

    # 3. אם הסטודנט שולט בכל הצמתים - נבחר את הצומת עם הציון הנמוך ביותר לשימור ידע
    if not target_concept_id:
        target_concept_id = min(KNOWLEDGE_GRAPH.keys(), key=lambda cid: progress.mastery.get(cid, 0.0))

    # 4. מתוך צומת היעד, נשלוף תרגיל שעדיין לא הושלם (מסודר מהקל לקשה)
    concept_exercises = sorted(
        [ex for ex in EXERCISES if ex.concept_id == target_concept_id],
        key=lambda ex: ex.difficulty,
    )
    for ex in concept_exercises:
        if ex.id not in progress.completed_exercises:
            return ex

    return concept_exercises[-1]
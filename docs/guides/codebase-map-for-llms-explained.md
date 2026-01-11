# Codebase Maps for LLMs: A Beginner's Guide

## How Portcullis Helps AI Write Better Code

**Audience:** Students, newcomers to software engineering, non-technical stakeholders
**Prerequisites:** Basic understanding of what code is
**Reading Time:** 20 minutes

---

## Part 1: The Problem We're Solving

### What is an LLM?

An **LLM** (Large Language Model) is the technology behind tools like ChatGPT, GitHub Copilot, and Claude. Think of it as a very smart autocomplete that can write entire programs.

When you type a question or request, the LLM predicts what should come next based on patterns it learned from millions of code examples.

### The Big Problem

**LLMs are trained on general code, not YOUR code.**

Imagine you're a new employee at a company. On your first day, someone says:

> "Hey, can you update the customer notification system?"

You might think:
- "I'll create a new `sendEmail()` function!"

But the company already has:
- `NotificationService.dispatch()` that handles all notifications

You just didn't know it existed. You'd create duplicate code that doesn't fit with the rest of the system.

**LLMs have this exact problem.** They can't see your codebase, so they make stuff up.

### What "Hallucination" Means

When an LLM "hallucinates," it confidently generates something that doesn't exist:

```python
# LLM generates this:
user.getFullName()  # This method doesn't exist!

# What actually exists in your codebase:
user.first_name + " " + user.last_name  # This is how you do it
```

The LLM wasn't lying—it just didn't know what methods your `User` class actually has.

---

## Part 2: Our Solution - Give the LLM a "Map"

### The Core Idea

Before the LLM writes any code, we show it:

1. "Here's what already exists in this codebase"
2. "Here's what methods you can use"
3. "Here's how similar code does it"
4. "Here's the history of why this code exists"

It's like giving the new employee a complete orientation guide before they start working.

### What We're Building: The Interface Context Provider

We're building a system that:

1. **Reads** your entire codebase
2. **Understands** the structure (classes, methods, inheritance)
3. **Summarizes** it in a way the LLM can use
4. **Prevents** the LLM from making stuff up

---

## Part 3: Basic Concepts You Need to Know

### Concept 1: Classes and Methods

A **class** is like a blueprint. A **method** is an action that blueprint can do.

```python
# A class is like a blueprint for a "Dog"
class Dog:
    # Methods are things a Dog can DO
    def bark(self):
        print("Woof!")

    def eat(self, food):
        print(f"Eating {food}")

    def sleep(self):
        print("Zzzzz...")
```

If you have a `Dog`, you can call its methods:

```python
my_dog = Dog()
my_dog.bark()        # Output: Woof!
my_dog.eat("kibble") # Output: Eating kibble
```

### Concept 2: Inheritance (Parent and Child Classes)

**Inheritance** means a class can "inherit" abilities from another class.

```python
# Parent class (also called "base class")
class Animal:
    def breathe(self):
        print("Breathing...")

    def eat(self):
        print("Eating...")

# Child class (also called "subclass")
# The (Animal) part means "Dog inherits from Animal"
class Dog(Animal):
    def bark(self):
        print("Woof!")
```

Now `Dog` can do everything `Animal` can do, PLUS its own stuff:

```python
my_dog = Dog()
my_dog.breathe()  # Works! Inherited from Animal
my_dog.eat()      # Works! Inherited from Animal
my_dog.bark()     # Works! Dog's own method
```

**Visual representation:**

```
        ┌──────────────┐
        │    Animal    │  ← Parent class
        │──────────────│
        │ breathe()    │
        │ eat()        │
        └──────┬───────┘
               │
               │  inherits from
               ▼
        ┌──────────────┐
        │     Dog      │  ← Child class
        │──────────────│
        │ bark()       │  ← Dog's own method
        │              │
        │ + breathe()  │  ← Inherited
        │ + eat()      │  ← Inherited
        └──────────────┘
```

### Concept 3: Method Overriding

Sometimes a child class wants to do something **differently** than its parent.

```python
class Animal:
    def speak(self):
        print("Some generic sound")

class Dog(Animal):
    def speak(self):  # Same name as parent's method
        print("Woof!")  # But different behavior!

class Cat(Animal):
    def speak(self):
        print("Meow!")
```

```python
generic_animal = Animal()
generic_animal.speak()  # Output: Some generic sound

dog = Dog()
dog.speak()  # Output: Woof!  (Dog's version, not Animal's)

cat = Cat()
cat.speak()  # Output: Meow!  (Cat's version)
```

This is called **"overriding"** - the child class replaces the parent's method with its own.

### Concept 4: Siblings

Classes that share the same parent are called **siblings**.

```
              ┌──────────────┐
              │    Animal    │  ← Parent
              └──────┬───────┘
                     │
        ┌────────────┼────────────┐
        ▼            ▼            ▼
   ┌─────────┐  ┌─────────┐  ┌─────────┐
   │   Dog   │  │   Cat   │  │  Bird   │
   └─────────┘  └─────────┘  └─────────┘
        ↑            ↑            ↑
        └────────────┴────────────┘
              These are SIBLINGS
         (they share the same parent)
```

---

## Part 4: A Real-World Example

### The Django Framework

Django is a popular web framework (think: a toolkit for building websites). It needs to work with different databases:

- PostgreSQL
- MySQL
- SQLite
- Oracle

Each database has slightly different quirks, but most of the code is the same.

### How Django Organizes This

Django uses inheritance to share common code:

```
                 ┌─────────────────────┐
                 │   BaseSQLCompiler   │  ← Parent class
                 │─────────────────────│     (shared code)
                 │ compile()           │
                 │ get_select()        │
                 │ quote_name()        │
                 └──────────┬──────────┘
                            │
         ┌──────────────────┼──────────────────┐
         ▼                  ▼                  ▼
┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│ PostgreSQL      │ │ MySQL           │ │ SQLite          │
│ SQLCompiler     │ │ SQLCompiler     │ │ SQLCompiler     │
│─────────────────│ │─────────────────│ │─────────────────│
│ quote_name()    │ │ (no overrides)  │ │ (no overrides)  │
│ ↑ OVERRIDES!    │ │                 │ │                 │
└─────────────────┘ └─────────────────┘ └─────────────────┘
```

**Key observation:** Only PostgreSQL overrides `quote_name()`. The others just use the parent's version.

### The Problem for LLMs

If an LLM is asked to modify this code, it needs to know:

1. What methods exist in each class
2. Which methods are overridden vs inherited
3. What siblings do (MySQL and SQLite don't override this)
4. Why PostgreSQL is different (security reason!)

**Without this context, the LLM might:**
- Add the fix in the wrong place
- Not realize it could go in the base class
- Create a new method with a wrong name
- Keep redundant code that should be removed

---

## Part 5: What Portcullis Does

### Step 1: Read the Codebase

Portcullis scans all your code files and extracts:
- Every class
- Every method
- Every relationship (who inherits from whom)

### Step 2: Build a Map

It creates a structured "map" showing:

```
CLASS: PostgreSQLCompiler
├── FILE: django/db/backends/postgresql/compiler.py
├── PARENT: BaseSQLCompiler
├── SIBLINGS: MySQLCompiler, SQLiteCompiler, OracleCompiler
│
├── INHERITED METHODS (from parent, unchanged):
│   ├── compile()
│   ├── get_select()
│   └── get_ordering()
│
├── OVERRIDDEN METHODS (parent has it, we changed it):
│   └── quote_name()  ← We do this differently!
│
└── NEW METHODS (only we have):
    └── (none)

SIBLING COMPARISON:
├── MySQLCompiler:   No overrides
├── SQLiteCompiler:  No overrides
└── OracleCompiler:  No overrides
```

### Step 3: Show the LLM

Before the LLM writes any code, we show it this map:

```
╔════════════════════════════════════════════════════════════════╗
║                      CODEBASE CONTEXT                          ║
╠════════════════════════════════════════════════════════════════╣

📍 CLASS: PostgreSQLCompiler
📁 FILE:  django/db/backends/postgresql/compiler.py
👆 PARENT: BaseSQLCompiler
👥 SIBLINGS: MySQLCompiler, SQLiteCompiler, OracleCompiler

────────────────────────────────────────────────────────────────
                    METHOD BREAKDOWN
────────────────────────────────────────────────────────────────

🆕 NEW METHODS (only in this class):
   None

🔄 OVERRIDDEN METHODS (changed from parent):
   quote_name()  ← ONLY PostgreSQL does this!

📥 INHERITED METHODS (from parent, unchanged):
   compile(), get_select(), get_ordering()

────────────────────────────────────────────────────────────────
                    SIBLING COMPARISON
────────────────────────────────────────────────────────────────

Do siblings override quote_name()?
   MySQLCompiler:   ❌ No
   SQLiteCompiler:  ❌ No
   OracleCompiler:  ❌ No

💡 INSIGHT: Only PostgreSQL overrides this method.
   Consider: Can this logic be moved to the base class?

╚════════════════════════════════════════════════════════════════╝
```

### Step 4: LLM Makes Better Decisions

Now the LLM knows:

- "PostgreSQL is the only one that overrides this"
- "The siblings don't need special handling"
- "Maybe this logic should be in the base class instead"

**Result:** The LLM produces architecturally-correct code that matches what an expert would write.

---

## Part 6: The "Redundant Code" Problem

### What Happens During Refactoring

Sometimes code changes make other code unnecessary. Example:

**Before:** PostgreSQL has a special check for security.

```python
# PostgreSQL-specific (compiler.py)
class PostgreSQLCompiler(BaseSQLCompiler):
    def quote_name(self, name):
        if "$" in name:  # Security check
            raise ValueError("Dollar signs not allowed!")
        return super().quote_name(name)
```

**After:** We add a feature flag so ANY database can use this check.

```python
# Base class (now handles the check)
class BaseSQLCompiler:
    def quote_name(self, name):
        if self.features.prohibits_dollar_signs:  # NEW: feature flag
            if "$" in name:
                raise ValueError("Dollar signs not allowed!")
        # ... rest of method
```

### The Problem

After this change, the PostgreSQL override becomes **redundant**:

```python
# PostgreSQL-specific (NOW UNNECESSARY!)
class PostgreSQLCompiler(BaseSQLCompiler):
    def quote_name(self, name):
        if "$" in name:  # This check is now in the parent!
            raise ValueError("Dollar signs not allowed!")
        return super().quote_name(name)  # Just calls parent
```

This code does nothing useful anymore—the parent class handles everything.

### What Portcullis Detects

After you make changes, Portcullis analyzes:

1. **Before:** What did each class do?
2. **After:** What does each class do now?
3. **Compare:** Is any code now redundant?

```
🔍 REDUNDANT CODE DETECTED

Location: postgresql/compiler.py:PostgreSQLCompiler.quote_name()
Confidence: 95%

Evidence:
• Base method grew from 8 → 14 lines
• Base method now checks: features.prohibits_dollar_signs
• Override is now a "thin wrapper" (only calls super)

Recommendation:
Remove this override - base class handles it now.
```

---

## Part 7: Learning from History

### The Pattern Library

Portcullis doesn't just look at current code—it learns from **history**.

By scanning thousands of past commits, it learns patterns like:

> "When developers add a feature flag to a base class, they **remove the override** 87% of the time."

### How This Helps

When you're about to make a change, Portcullis tells you:

```
📊 HISTORICAL PATTERN DETECTED

Your change: "Add feature flag to base class"

Similar changes in this codebase: 47 found

What happened in 87% of cases:
✓ Logic was centralized in base class
✓ Backend-specific override was removed
✓ Error messages were made generic

Recommendations:
1. Consider moving the check to BaseSQLCompiler
2. Look for overrides that can be deleted
3. Update error messages to work for any backend
```

This is like having a senior developer who remembers every past decision!

---

## Part 8: The Big Picture

### Before Portcullis

```
┌─────────────────────────────────────────────────────────────────────────┐
│                                                                         │
│    WITHOUT CODEBASE CONTEXT                                             │
│                                                                         │
│    ┌─────────┐         ┌─────────────────┐         ┌────────────────┐  │
│    │  User   │ ──────► │      LLM        │ ──────► │  Bad Code      │  │
│    │ Request │         │ (guessing)      │         │  - Wrong names │  │
│    └─────────┘         └─────────────────┘         │  - Duplicates  │  │
│                                                    │  - Wrong place │  │
│                                                    │  - Redundant   │  │
│                                                    └────────────────┘  │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### After Portcullis

```
┌─────────────────────────────────────────────────────────────────────────┐
│                                                                         │
│    WITH CODEBASE CONTEXT                                                │
│                                                                         │
│    ┌─────────┐         ┌─────────────────┐         ┌────────────────┐  │
│    │  User   │ ──────► │   Portcullis    │ ──────► │  LLM           │  │
│    │ Request │         │ (builds context)│         │ (sees the map) │  │
│    └─────────┘         └────────┬────────┘         └───────┬────────┘  │
│                                 │                          │           │
│                                 ▼                          ▼           │
│                        ┌─────────────────┐         ┌────────────────┐  │
│                        │  "Here's what   │         │  Good Code     │  │
│                        │   exists..."    │         │  - Right names │  │
│                        │  - Classes      │         │  - Reuses code │  │
│                        │  - Methods      │         │  - Right place │  │
│                        │  - History      │         │  - No redundant│  │
│                        │  - Patterns     │         └────────────────┘  │
│                        └─────────────────┘                             │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Part 9: Real Results

### The Django Benchmark

We tested this with a real Django security fix:

| Approach | Match to Expert Solution |
|----------|-------------------------|
| Without Portcullis (Copilot alone) | 33% |
| With Portcullis | **83%** |

### What This Means

- **33%:** LLM added the feature flag but kept redundant code
- **83%:** LLM centralized the logic AND removed the override, matching what a Django maintainer would do

---

## Part 10: Key Vocabulary Recap

| Term | Simple Explanation | Example |
|------|-------------------|---------|
| **Class** | A blueprint for creating objects | `class Dog:` |
| **Method** | A function inside a class | `def bark(self):` |
| **Inheritance** | A class getting abilities from another | `class Dog(Animal):` |
| **Parent/Base class** | The class being inherited from | `Animal` |
| **Child/Subclass** | The class that inherits | `Dog` |
| **Override** | Replacing a parent's method | Dog has its own `speak()` |
| **Inherited** | Using a parent's method as-is | Dog uses Animal's `breathe()` |
| **Sibling** | Classes with the same parent | Dog and Cat (both inherit Animal) |
| **Interface** | The list of methods a class has | Dog's interface: bark, speak, breathe, eat |
| **Hallucination** | LLM making up things that don't exist | Inventing `dog.fly()` |
| **Thin Wrapper** | Code that only calls the parent method | Redundant override |
| **Feature Flag** | A setting that enables/disables behavior | `features.prohibits_dollar_signs` |

---

## Part 11: Why This Matters

### The Real-World Impact

In the Django benchmark:

| Without Context | With Context |
|-----------------|--------------|
| LLM added code to wrong file | LLM knew the right location |
| LLM didn't know about base class | LLM saw the inheritance chain |
| LLM kept redundant code | LLM knew to remove override |
| 33% match to expert solution | **83% match to expert solution** |

### The Simple Truth

> LLMs are smart, but they can't see your codebase.
>
> **Give them a map, and they'll navigate correctly.**
>
> Leave them blind, and they'll guess (often wrong).

---

## Part 12: How Portcullis Works Under the Hood

### The Four Main Components

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        PORTCULLIS ARCHITECTURE                          │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  1. INTERFACE MAP GENERATOR                                             │
│     "What classes and methods exist? How are they related?"             │
│                                                                         │
│     - Reads all code files                                              │
│     - Builds inheritance trees                                          │
│     - Classifies methods (inherited, overridden, new)                   │
│     - Compares siblings                                                 │
│                                                                         │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  2. THIN WRAPPER DETECTOR                                               │
│     "Is this method just calling the parent method?"                    │
│                                                                         │
│     - Analyzes method code structure                                    │
│     - Detects super() calls                                             │
│     - Finds feature flag checks                                         │
│     - Scores confidence (0-100%)                                        │
│                                                                         │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  3. REDUNDANCY DETECTOR                                                 │
│     "After this change, is any code now unnecessary?"                   │
│                                                                         │
│     - Compares before/after states                                      │
│     - Finds overrides that became redundant                             │
│     - Gathers evidence                                                  │
│     - Recommends cleanup                                                │
│                                                                         │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  4. PATTERN LIBRARY                                                     │
│     "What do developers usually do in this situation?"                  │
│                                                                         │
│     - Scans git history                                                 │
│     - Learns refactoring patterns                                       │
│     - Calculates frequencies (87% removed override, etc.)               │
│     - Suggests follow-through actions                                   │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### How They Work Together

```
User asks: "Add a feature flag for this security check"

         │
         ▼
┌─────────────────┐
│ 1. Interface Map │──► "Here's the class hierarchy"
│    Generator     │    "Here's who overrides what"
└────────┬────────┘    "Siblings don't override this"
         │
         ▼
┌─────────────────┐
│ 2. Pattern      │──► "Similar changes usually..."
│    Library      │    "...centralize to base class"
└────────┬────────┘    "...remove the override"
         │
         ▼
┌─────────────────┐
│ LLM makes       │──► Produces correct code
│ changes         │    using all the context
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ 3. Redundancy   │──► "This override is now redundant"
│    Detector     │    "Confidence: 95%"
└────────┬────────┘    "Evidence: base handles it now"
         │
         ▼
┌─────────────────┐
│ 4. Thin Wrapper │──► "Override only calls super()"
│    Detector     │    "Remove it!"
└─────────────────┘
```

---

## Summary

### What We Built

**Portcullis** is a system that gives LLMs the context they need to write correct code:

1. **Interface Maps** — Show what classes and methods exist
2. **Sibling Analysis** — Compare how peer classes work
3. **Redundancy Detection** — Find code that should be removed
4. **Pattern Library** — Learn from repository history

### Why It Works

LLMs are good at patterns but bad at knowing your specific codebase.

By giving them a "map" of:
- What exists
- How things are related
- What patterns are common
- What's now redundant

...they can make decisions that match what a senior developer would do.

### The Result

**Without Portcullis:** 33% match to expert solution
**With Portcullis:** 83% match to expert solution

---

*This is what we're building into Portcullis — a way to give LLMs accurate knowledge about your codebase so they stop making stuff up!*

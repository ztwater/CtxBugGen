# Bug Type Definitions

As we generate *CtxBugs* through a task-specific manner, we construct this bug type taxonomy to distinguish bugs within the scope of each adaptation task to highlight their differences.

Bugs of all types in the following fail the tests in the target context and their code does not match the solution. 

## Interface Specification

- **Incorrect Parameter (Rule 1):** The parameters (in the method signature) do not match the solution code and lead to incorrect program behaviors, including different parameter numbers, incorrect parameter types or incorrect default values. Note that different parameter names  do not belong to its signature and do not affect the method functionality, hence they are not considered a bug.
- **Incorrect Return (Rule 2): **The return values do not match the solution code and lead to incorrect program behaviors. In the interface specification task, *CtxBugs* are only generated at the return statements. Hence,  we classify bugs as this type to emphasize LLMs' failures in aligning the outputs with requirements (rather than specific operations within the statements).

---

## Functionality Customization

- **Incorrect Condition (Rule 3, 4, 6): **The expression in an conditional does not match the solution code and leads to incorrect program behavior, e.g., the condition in an `if` or `while` statement.
- **Incorrect Argument (Rule 3, 7):** A method call is made with incorrect arguments that do not match the solution code and lead to the incorrect program behaviors.
- **Incorrect Initialization (Rule 3, 5):** A local variable is initialized with an incorrect constant value that does not match the solution code and leads to incorrect program behaviors, e.g., `sum = 0 -> sum = -1` .
- **Incorrect Calculation (Rule 3, 4, 5):** The numerical or formula-based calculation is incorrect, e.g., wrong calculation of kurtosis.
- **Incorrect Data Operation (Rule 5, 7):**  A data handling operation does not match the solution code and leads to incorrect program behavior, e.g., replacing a row of data instead of adding one, or vice versa.
- **Incorrect Type Operation (Rule 5, 7): **An illegal or unintended operation is performed on an object due to a missing or incorrect type conversion.
- **Incorrect Indexing (Rule 3):** An incorrect index or key is used to access a data structure, e.g., a list, array, or dictionary.

---

## Identifier Reference

- **Misassigned Identifier (Rule 9):** Variable misuse, i.e., incorrect reference to a local variable, e.g., confusing variables `a` and `b`. 
- **Missing Context (Rule 8):** Failure to use the bounded identifiers available in the context to implement requirements (e.g.,  member variables or methods) which leads to incorrect program behavior. This happens when they implement corresponding requirement from scratch, e.g., ignoring the `read()` method in the context, and implement an incorrect one.
- **Context Misuse (Rule 8):** Incorrect usage of bounded identifiers in the context, which does not match the solution code and leads to incorrect program behavior, e.g., call an method in the context using wrong arguments and visit an attribute with wrong operation. These are different from the types in Functionality Customization above, as they only focus on the non-bounded identifiers.

---

## Dependency Constraint

- **Missing Library (Rule 10):** Failure to use the required API from the correct code, often by reimplementing the functionality instead of making the appropriate library call.
- **Library Misuse (Rule 10):** Incorrect usage of an API, including calls to incorrect/deprecated APIs or incorrect reference their names.
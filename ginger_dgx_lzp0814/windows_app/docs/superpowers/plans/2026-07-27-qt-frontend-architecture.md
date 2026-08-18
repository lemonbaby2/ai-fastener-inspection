# Qt Frontend Architecture Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a complete Qt6 Widgets DGX desktop frontend with modular pages, mock platform data, a UI state machine, and thread-pool-backed async services.

**Architecture:** Keep `MainWindow` as the App Shell and move business UI into focused page classes. Use `AppStateMachine`, `WorkerPool`, `MockPlatformGateway`, and `ActionClient` as the boundary between views and future backend integration.

**Tech Stack:** C++17, Qt6 Widgets, Qt6 Core, Qt6 Test, Qt6 Network/WebSockets/Sql already linked by the project.

---

## File Structure

- Create `src/state/appmodels.h`: shared lightweight data structs and enums.
- Create `src/core/appstatemachine.h/.cpp`: deterministic application state transitions.
- Create `src/core/workerpool.h/.cpp`: thin wrapper around `QThreadPool`.
- Create `src/services/mockplatformgateway.h/.cpp`: mock platform data, timers, and async simulation hooks.
- Create `src/services/actionclient.h/.cpp`: action request lifecycle and feedback generation.
- Create `src/pages/basepage.h/.cpp`: lifecycle interface for all views.
- Create `src/ui/uifactory.h/.cpp`: common widgets, tables, buttons, panels, and styling helpers.
- Create `src/pages/dashboardpage.h/.cpp`
- Create `src/pages/classespage.h/.cpp`
- Create `src/pages/taskspage.h/.cpp`
- Create `src/pages/devicecontrolpage.h/.cpp`
- Create `src/pages/visiondatapage.h/.cpp`
- Create `src/pages/modelspage.h/.cpp`
- Create `src/pages/auditpage.h/.cpp`
- Create `src/pages/userspage.h/.cpp`
- Create `src/pages/developerpage.h/.cpp`
- Create `src/pages/settingspage.h/.cpp`
- Modify `src/appshell/mainwindow.h/.cpp`: route pages, mount/unmount, global status, emergency stop.
- Modify `src/main.cpp`: stable application metadata and font fallback.
- Modify `CMakeLists.txt`: add new sources and Qt Test target.
- Create `tests/test_appstatemachine.cpp`
- Create `tests/test_workerpool.cpp`

## Tasks

### Task 1: Test Harness And Core State Tests

**Files:**
- Modify: `CMakeLists.txt`
- Create: `tests/test_appstatemachine.cpp`

- [ ] **Step 1: Add Qt Test target and state-machine test file**

Test content:

```cpp
#include <QtTest/QtTest>
#include "core/appstatemachine.h"

class TestAppStateMachine : public QObject {
    Q_OBJECT

private slots:
    void startsInStarting();
    void canEnterObservingAndControl();
    void emergencyStopBlocksControlUntilReset();
};

void TestAppStateMachine::startsInStarting() {
    AppStateMachine machine;
    QCOMPARE(machine.state(), AppRunState::Starting);
    QCOMPARE(machine.controlMode(), ControlMode::None);
}

void TestAppStateMachine::canEnterObservingAndControl() {
    AppStateMachine machine;
    QVERIFY(machine.transitionTo(AppRunState::Observing));
    QVERIFY(machine.startControl(ControlMode::DeveloperDebug));
    QCOMPARE(machine.state(), AppRunState::Controlling);
    QCOMPARE(machine.controlMode(), ControlMode::DeveloperDebug);
    QVERIFY(machine.stopControl());
    QCOMPARE(machine.state(), AppRunState::Observing);
}

void TestAppStateMachine::emergencyStopBlocksControlUntilReset() {
    AppStateMachine machine;
    machine.transitionTo(AppRunState::Observing);
    QVERIFY(machine.triggerEmergencyStop());
    QCOMPARE(machine.state(), AppRunState::EmergencyStopped);
    QVERIFY(!machine.startControl(ControlMode::Teacher));
    QVERIFY(machine.resetEmergencyStop());
    QCOMPARE(machine.state(), AppRunState::Observing);
    QVERIFY(machine.startControl(ControlMode::Teacher));
}

QTEST_MAIN(TestAppStateMachine)
#include "test_appstatemachine.moc"
```

- [ ] **Step 2: Run RED build**

Run: `cmake -S . -B build && cmake --build build`

Expected: build fails because `core/appstatemachine.h` does not exist.

- [ ] **Step 3: Implement minimal `AppStateMachine`**

Add enum values and methods used by the tests:

```cpp
enum class AppRunState { Starting, Offline, Observing, Controlling, Capturing, EmergencyStopped, Error };
enum class ControlMode { None, Teacher, StudentGrant, DeveloperDebug };
```

Provide `state()`, `controlMode()`, `transitionTo()`, `startControl()`, `stopControl()`, `triggerEmergencyStop()`, and `resetEmergencyStop()`.

- [ ] **Step 4: Run GREEN build and test**

Run: `cmake --build build && ./build/test_appstatemachine`

Expected: executable builds and the three tests pass.

### Task 2: Worker Pool Test And Implementation

**Files:**
- Create: `tests/test_workerpool.cpp`
- Create: `src/core/workerpool.h`
- Create: `src/core/workerpool.cpp`
- Modify: `CMakeLists.txt`

- [ ] **Step 1: Write worker pool test**

```cpp
#include <QtTest/QtTest>
#include <QSignalSpy>
#include "core/workerpool.h"

class TestWorkerPool : public QObject {
    Q_OBJECT

private slots:
    void runsTaskAndReturnsResult();
};

void TestWorkerPool::runsTaskAndReturnsResult() {
    WorkerPool pool;
    QSignalSpy spy(&pool, &WorkerPool::taskFinished);

    pool.run("sample", []() {
        return QVariant(QStringLiteral("ok"));
    });

    QVERIFY(spy.wait(1000));
    QCOMPARE(spy.takeFirst().at(0).toString(), QStringLiteral("sample"));
}

QTEST_MAIN(TestWorkerPool)
#include "test_workerpool.moc"
```

- [ ] **Step 2: Run RED test**

Run: `cmake --build build`

Expected: build fails because `WorkerPool` is missing.

- [ ] **Step 3: Implement `WorkerPool`**

Use `QThreadPool`, `QRunnable::create`, `QMetaObject::invokeMethod`, and queued delivery to emit `taskFinished(QString, QVariant)`.

- [ ] **Step 4: Run GREEN test**

Run: `cmake --build build && ./build/test_workerpool`

Expected: task emits `sample` within one second.

### Task 3: Shared Models And Mock Services

**Files:**
- Create: `src/state/appmodels.h`
- Create: `src/services/mockplatformgateway.h/.cpp`
- Create: `src/services/actionclient.h/.cpp`

- [ ] **Step 1: Define shared model structs**

Define `DeviceInfo`, `CameraInfo`, `CourseInfo`, `TaskInfo`, `AuditEntry`, `ActionFeedback`, `MetricItem`, and enums for `ActionStatus` and `Severity`.

- [ ] **Step 2: Build mock platform gateway**

Expose methods returning deterministic lists for dashboard, classes, tasks, cameras, audits, users, developer metrics, and settings. Add a `QTimer` for simulated status ticks.

- [ ] **Step 3: Build action client**

Expose `submitAction(label, functionName, priority)` and emit `feedbackAdded(ActionFeedback)`. P0 emergency and stop actions return quickly; selected mock actions return blocked reasons such as `near_obstacle` or `grant_expired`.

- [ ] **Step 4: Verify compile**

Run: `cmake --build build`

Expected: services compile without UI pages depending on backend code.

### Task 4: UI Factory And Base Page

**Files:**
- Create: `src/pages/basepage.h/.cpp`
- Create: `src/ui/uifactory.h/.cpp`

- [ ] **Step 1: Add page lifecycle base**

`BasePage` derives from `QWidget`, stores page id/title, and exposes virtual `mount()` and `unmount()` slots.

- [ ] **Step 2: Add UI helpers**

Implement helpers for panel `QGroupBox`, status pill `QLabel`, primary/danger/warning/tool buttons, read-only table setup, section header, and key-value rows.

- [ ] **Step 3: Verify compile**

Run: `cmake --build build`

Expected: base classes and UI helpers compile.

### Task 5: Core Pages

**Files:**
- Create all `src/pages/*page.h/.cpp` files listed in File Structure.

- [ ] **Step 1: Implement dashboard, classes, tasks**

Use mock gateway data to render operational teaching views: today's course, pending approvals, task status, class members, invitation codes, task authorization, and progress.

- [ ] **Step 2: Implement device control**

Render safety bar, chassis controls, speed settings, upper-body controls, map/SLAM panel, joint table, and action feedback stream. Connect buttons to `ActionClient`.

- [ ] **Step 3: Implement vision and data**

Render main video placeholder, six camera tiles, YOLO controls, capture buttons, detection list, camera status table, and dataset records. Switching camera updates the main stream state.

- [ ] **Step 4: Implement remaining pages**

Models, audit, users, developer, and settings should each have real operational controls, tables, and mock data, with no centered placeholder pages.

- [ ] **Step 5: Verify compile**

Run: `cmake --build build`

Expected: all pages compile.

### Task 6: App Shell Integration

**Files:**
- Modify: `src/appshell/mainwindow.h`
- Modify: `src/appshell/mainwindow.cpp`
- Modify: `src/main.cpp`

- [ ] **Step 1: Replace monolithic page construction**

Instantiate `AppStateMachine`, `WorkerPool`, `MockPlatformGateway`, `ActionClient`, and all page classes in `MainWindow`.

- [ ] **Step 2: Add lifecycle routing**

When the navigation index changes, call `unmount()` on the previous `BasePage`, set the stacked page, then call `mount()` on the new page.

- [ ] **Step 3: Wire global status and emergency stop**

Status bar reflects state, device, user, latency, and control mode. Global emergency stop calls `ActionClient` and transitions state to `EmergencyStopped`.

- [ ] **Step 4: Verify build**

Run: `cmake --build build`

Expected: application binary builds.

### Task 7: Final Verification

**Files:**
- Read: `docs/superpowers/specs/2026-07-27-qt-frontend-architecture-design.md`

- [ ] **Step 1: Run tests**

Run: `ctest --test-dir build --output-on-failure`

Expected: Qt Test executables pass.

- [ ] **Step 2: Run full build**

Run: `cmake --build build`

Expected: exit code 0.

- [ ] **Step 3: Inspect status**

Run: `git status --short`

Expected: only intended frontend, test, CMake, and documentation files changed.

## Self-Review

- Spec coverage: Tasks cover modular shell, lifecycle pages, mock backend boundary, state machine, worker pool, action feedback, and complete navigation.
- Placeholder scan: No task depends on an unspecified backend or hidden API.
- Type consistency: State machine, worker pool, gateway, action client, page, and UI helper names match the planned file paths.

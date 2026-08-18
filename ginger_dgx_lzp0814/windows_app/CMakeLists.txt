cmake_minimum_required(VERSION 3.16)
project(DGX_Platform_Console VERSION 1.9.0 LANGUAGES CXX)

# 全局强制 C++17
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# 自动处理 Qt 的 MOC, UIC, RCC
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTOUIC ON)
set(CMAKE_AUTORCC ON)

# 仅引入 Qt6 模块
find_package(Qt6 REQUIRED COMPONENTS Core Gui Widgets Network WebSockets Test)

# 暂时注释掉 OpenCV，排查是否是它污染了编译环境
# find_package(OpenCV REQUIRED)

add_executable(${PROJECT_NAME} 
    src/main.cpp 
    src/core/appstatemachine.cpp
    src/core/workerpool.cpp
    src/state/controlgrantmodel.cpp
    src/state/precisioncontrolmodel.cpp
    src/services/actionclient.cpp
    src/services/sessionclient.cpp
    src/services/sessionclient.h
    src/services/auditclient.cpp
    src/services/auditclient.h
    src/services/platformgateway.h
    src/services/httpplatformgateway.cpp
    src/services/httpplatformgateway.h
    src/services/mockplatformgateway.cpp
    src/services/mockplatformgateway.h
    src/services/windowsvoicerecorder.cpp
    src/services/windowsvoicerecorder.h
    src/services/teachingrepository.cpp
    src/services/teachingrepository.h
    src/pages/basepage.cpp
    src/pages/authpage.cpp
    src/pages/dashboardpage.cpp
    src/pages/classespage.cpp
    src/pages/taskspage.cpp
    src/pages/secondaryprogrammingpage.cpp
    src/pages/devicecontrolpage.cpp
    src/pages/visiondatapage.cpp
    src/pages/modelspage.cpp
    src/pages/auditpage.cpp
    src/pages/userspage.cpp
    src/pages/developerpage.cpp
    src/pages/settingspage.cpp
    src/pages/speechtextpage.cpp
    src/pages/chassisjointpage.cpp
    src/ui/uifactory.cpp
    src/appshell/mainwindow.cpp 
    src/appshell/mainwindow.h
)

# 目标级别二次强制 C++17
target_compile_features(${PROJECT_NAME} PRIVATE cxx_std_17)
target_include_directories(${PROJECT_NAME} PRIVATE src)

# 仅链接 Qt6
target_link_libraries(${PROJECT_NAME} PRIVATE
    Qt6::Core Qt6::Gui Qt6::Widgets Qt6::Network Qt6::WebSockets
    # ${OpenCV_LIBS}
)
if(WIN32)
    target_link_libraries(${PROJECT_NAME} PRIVATE winmm)
endif()

enable_testing()

add_executable(test_appstatemachine
    src/core/appstatemachine.cpp
    tests/test_appstatemachine.cpp
)

target_include_directories(test_appstatemachine PRIVATE src)
target_compile_features(test_appstatemachine PRIVATE cxx_std_17)
target_link_libraries(test_appstatemachine PRIVATE Qt6::Core Qt6::Test)
add_test(NAME test_appstatemachine COMMAND test_appstatemachine)

add_executable(test_workerpool
    src/core/workerpool.cpp
    tests/test_workerpool.cpp
)

target_include_directories(test_workerpool PRIVATE src)
target_compile_features(test_workerpool PRIVATE cxx_std_17)
target_link_libraries(test_workerpool PRIVATE Qt6::Core Qt6::Test)
add_test(NAME test_workerpool COMMAND test_workerpool)

add_executable(test_actionclient
    src/core/workerpool.cpp
    src/services/actionclient.cpp
    tests/test_actionclient.cpp
)

target_include_directories(test_actionclient PRIVATE src)
target_compile_features(test_actionclient PRIVATE cxx_std_17)
target_link_libraries(test_actionclient PRIVATE Qt6::Core Qt6::Network Qt6::Test)
add_test(NAME test_actionclient COMMAND test_actionclient)

add_executable(test_sessionclient
    src/services/sessionclient.cpp
    src/services/sessionclient.h
    tests/test_sessionclient.cpp
)

target_include_directories(test_sessionclient PRIVATE src)
target_compile_features(test_sessionclient PRIVATE cxx_std_17)
target_link_libraries(test_sessionclient PRIVATE Qt6::Core Qt6::Network Qt6::Test)
add_test(NAME test_sessionclient COMMAND test_sessionclient)

add_executable(test_auditclient
    src/core/workerpool.cpp
    src/services/actionclient.cpp
    src/services/sessionclient.cpp
    src/services/auditclient.cpp
    src/services/auditclient.h
    src/services/platformgateway.h
    tests/test_auditclient.cpp
)

target_include_directories(test_auditclient PRIVATE src)
target_compile_features(test_auditclient PRIVATE cxx_std_17)
target_link_libraries(test_auditclient PRIVATE Qt6::Core Qt6::Network Qt6::Test)
add_test(NAME test_auditclient COMMAND test_auditclient)

add_executable(test_precisioncontrolmodel
    src/state/precisioncontrolmodel.cpp
    tests/test_precisioncontrolmodel.cpp
)

target_include_directories(test_precisioncontrolmodel PRIVATE src)
target_compile_features(test_precisioncontrolmodel PRIVATE cxx_std_17)
target_link_libraries(test_precisioncontrolmodel PRIVATE Qt6::Core Qt6::Test)
add_test(NAME test_precisioncontrolmodel COMMAND test_precisioncontrolmodel)

add_executable(test_teachingrepository
    src/services/teachingrepository.cpp
    src/services/teachingrepository.h
    tests/test_teachingrepository.cpp
)

target_include_directories(test_teachingrepository PRIVATE src)
target_compile_features(test_teachingrepository PRIVATE cxx_std_17)
target_link_libraries(test_teachingrepository PRIVATE Qt6::Core Qt6::Test)
add_test(NAME test_teachingrepository COMMAND test_teachingrepository)

add_executable(test_pages_ui
    src/core/appstatemachine.cpp
    src/core/workerpool.cpp
    src/state/controlgrantmodel.cpp
    src/state/precisioncontrolmodel.cpp
    src/services/actionclient.cpp
    src/services/sessionclient.cpp
    src/services/sessionclient.h
    src/services/auditclient.cpp
    src/services/auditclient.h
    src/services/platformgateway.h
    src/services/httpplatformgateway.cpp
    src/services/httpplatformgateway.h
    src/services/mockplatformgateway.cpp
    src/services/mockplatformgateway.h
    src/services/windowsvoicerecorder.cpp
    src/services/windowsvoicerecorder.h
    src/services/teachingrepository.cpp
    src/services/teachingrepository.h
    src/pages/basepage.cpp
    src/pages/authpage.cpp
    src/pages/dashboardpage.cpp
    src/pages/classespage.cpp
    src/pages/taskspage.cpp
    src/pages/secondaryprogrammingpage.cpp
    src/pages/devicecontrolpage.cpp
    src/pages/visiondatapage.cpp
    src/pages/modelspage.cpp
    src/pages/auditpage.cpp
    src/pages/userspage.cpp
    src/pages/developerpage.cpp
    src/pages/settingspage.cpp
    src/pages/speechtextpage.cpp
    src/pages/chassisjointpage.cpp
    src/ui/uifactory.cpp
    src/appshell/mainwindow.cpp
    tests/test_pages_ui.cpp
)

target_include_directories(test_pages_ui PRIVATE src)
target_compile_features(test_pages_ui PRIVATE cxx_std_17)
target_link_libraries(test_pages_ui PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets Qt6::Network Qt6::Test)
if(WIN32)
    target_link_libraries(test_pages_ui PRIVATE winmm)
endif()
add_test(NAME test_pages_ui COMMAND test_pages_ui)
set_tests_properties(test_pages_ui PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;GINGER_DISABLE_AUDIO_CAPTURE=1")

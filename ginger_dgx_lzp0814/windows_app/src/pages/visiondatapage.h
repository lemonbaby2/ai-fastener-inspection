#ifndef VISIONDATAPAGE_H
#define VISIONDATAPAGE_H

#include <QVector>

#include "pages/basepage.h"
#include "state/appmodels.h"

class QLabel;
class QComboBox;
class QButtonGroup;
class QNetworkAccessManager;
class QTableWidget;
class QTimer;

class VisionDataPage : public BasePage {
public:
    explicit VisionDataPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;
    void unmount() override;

private:
    void refreshCameras(const QVector<CameraInfo> &cameras);
    void selectCamera(int index);
    void refreshDetections(const QString &cameraId);
    void submitCapture(const QString &label, const QString &functionName);
    void requestCurrentFrame();

    QVector<CameraInfo> m_cameras;
    QComboBox *m_deviceSelector = nullptr;
    QLabel *m_videoTitle = nullptr;
    QLabel *m_videoStatus = nullptr;
    QLabel *m_videoProtocolBadge = nullptr;
    QLabel *m_videoFallbackBadge = nullptr;
    QLabel *m_videoFrameAgeLabel = nullptr;
    QLabel *m_videoErrorBanner = nullptr;
    QLabel *m_videoFrame = nullptr;
    QButtonGroup *m_cameraGroup = nullptr;
    QNetworkAccessManager *m_frameNetwork = nullptr;
    QTimer *m_frameTimer = nullptr;
    QTableWidget *m_cameraTable = nullptr;
    QTableWidget *m_detectionTable = nullptr;
    QTableWidget *m_datasetTable = nullptr;
    int m_currentCamera = 0;
    quint64 m_frameGeneration = 0;
    bool m_frameInFlight = false;
    bool m_yoloOverlay = true;
    bool m_recording = false;
};

#endif

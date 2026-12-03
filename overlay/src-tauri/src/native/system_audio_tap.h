#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef void (*lazur_system_audio_cb)(
    const float *samples,
    uint32_t frame_count,
    uint32_t channels,
    void *userdata
);

/// macOS 14.2+ with Core Audio process taps.
int lazur_system_audio_available(void);

/// Request system audio capture permission (macOS 14.4+).
int lazur_system_audio_request_permission(void);

/// Start global stereo system audio tap. Returns 0 on success.
int lazur_system_audio_start(lazur_system_audio_cb callback, void *userdata);

void lazur_system_audio_stop(void);

/// Output sample rate from tap (call after successful start).
double lazur_system_audio_sample_rate(void);

#ifdef __cplusplus
}
#endif

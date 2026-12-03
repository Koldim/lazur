#import <AVFoundation/AVFoundation.h>
#import <CoreAudio/AudioHardware.h>
#import <CoreAudio/AudioHardwareTapping.h>
#import <CoreAudio/CATapDescription.h>
#import <Foundation/Foundation.h>

#include "system_audio_tap.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    lazur_system_audio_cb callback;
    void *userdata;
    AudioObjectID tap_id;
    AudioObjectID aggregate_id;
    AudioDeviceIOProcID io_proc_id;
    AudioStreamBasicDescription format;
    int running;
} LazurSystemTap;

static LazurSystemTap g_tap = {0};

static void emit_buffer(const AudioBuffer *buf, LazurSystemTap *tap);

static NSString *read_tap_uid(AudioObjectID tap_id) {
    CFStringRef uid = NULL;
    UInt32 size = sizeof(uid);
    AudioObjectPropertyAddress addr = {
        .mSelector = kAudioTapPropertyUID,
        .mScope = kAudioObjectPropertyScopeGlobal,
        .mElement = kAudioObjectPropertyElementMain,
    };
    if (AudioObjectGetPropertyData(tap_id, &addr, 0, NULL, &size, &uid) == noErr && uid) {
        return (__bridge_transfer NSString *)uid;
    }
    return nil;
}

static void process_buffer_list(const AudioBufferList *list, LazurSystemTap *tap);

static int read_tap_format(AudioObjectID tap_id, AudioStreamBasicDescription *out) {
    AudioObjectPropertyAddress addr = {
        .mSelector = kAudioTapPropertyFormat,
        .mScope = kAudioObjectPropertyScopeGlobal,
        .mElement = kAudioObjectPropertyElementMain,
    };
    UInt32 size = sizeof(AudioStreamBasicDescription);
    OSStatus status = AudioObjectGetPropertyData(tap_id, &addr, 0, NULL, &size, out);
    return status == noErr ? 0 : (int)status;
}

static void process_buffer_list(const AudioBufferList *list, LazurSystemTap *tap) {
    if (!list) {
        return;
    }
    for (UInt32 i = 0; i < list->mNumberBuffers; i++) {
        emit_buffer(&list->mBuffers[i], tap);
    }
}

static void emit_buffer(const AudioBuffer *buf, LazurSystemTap *tap) {
    if (!buf->mData || buf->mDataByteSize == 0 || !tap->callback) {
        return;
    }

    UInt32 channels = buf->mNumberChannels;
    if (channels == 0) {
        return;
    }

    const AudioStreamBasicDescription *fmt = &tap->format;
    bool is_float = (fmt->mFormatFlags & kAudioFormatFlagIsFloat) != 0;
    UInt32 bytes_per_sample = fmt->mBitsPerChannel / 8;
    if (bytes_per_sample == 0) {
        bytes_per_sample = is_float ? 4 : 2;
    }

    UInt32 frame_count = buf->mDataByteSize / (channels * bytes_per_sample);
    if (frame_count == 0) {
        return;
    }

    float *mono = (float *)malloc(frame_count * sizeof(float));
    if (!mono) {
        return;
    }

    if (is_float && bytes_per_sample == sizeof(float)) {
        const float *src = (const float *)buf->mData;
        if (channels == 1) {
            memcpy(mono, src, frame_count * sizeof(float));
        } else {
            for (UInt32 i = 0; i < frame_count; i++) {
                double sum = 0.0;
                for (UInt32 ch = 0; ch < channels; ch++) {
                    sum += src[i * channels + ch];
                }
                mono[i] = (float)(sum / channels);
            }
        }
    } else if (bytes_per_sample == sizeof(int16_t)) {
        const int16_t *src = (const int16_t *)buf->mData;
        if (channels == 1) {
            for (UInt32 i = 0; i < frame_count; i++) {
                mono[i] = src[i] / 32768.0f;
            }
        } else {
            for (UInt32 i = 0; i < frame_count; i++) {
                double sum = 0.0;
                for (UInt32 ch = 0; ch < channels; ch++) {
                    sum += src[i * channels + ch] / 32768.0;
                }
                mono[i] = (float)(sum / channels);
            }
        }
    } else {
        free(mono);
        return;
    }

    tap->callback(mono, frame_count, 1, tap->userdata);
    free(mono);
}

static OSStatus lazur_io_proc(
    AudioObjectID inDevice,
    const AudioTimeStamp *inNow,
    const AudioBufferList *inInputData,
    const AudioTimeStamp *inInputTime,
    AudioBufferList *outOutputData,
    const AudioTimeStamp *inOutputTime,
    void *inClientData)
{
    (void)inDevice;
    (void)inNow;
    (void)inInputTime;
    (void)inOutputTime;

    LazurSystemTap *tap = (LazurSystemTap *)inClientData;
    if (!tap) {
        return noErr;
    }

    process_buffer_list(inInputData, tap);
    process_buffer_list(outOutputData, tap);

    return noErr;
}

int lazur_system_audio_available(void)
{
    if (@available(macOS 14.2, *)) {
        return 1;
    }
    return 0;
}

int lazur_system_audio_request_permission(void)
{
    // System audio capture (kTCCServiceAudioCapture) is prompted by the OS when the tap
    // is created — not the same as microphone permission.
    return 0;
}

double lazur_system_audio_sample_rate(void)
{
    if (g_tap.format.mSampleRate > 0.0) {
        return g_tap.format.mSampleRate;
    }
    return 48000.0;
}

int lazur_system_audio_start(lazur_system_audio_cb callback, void *userdata)
{
    if (!callback) {
        return -1;
    }
    if (g_tap.running) {
        return 0;
    }
    if (@available(macOS 14.2, *)) {
        @autoreleasepool {
            CATapDescription *tapDesc =
                [[CATapDescription alloc] initStereoGlobalTapButExcludeProcesses:@[]];
            if (!tapDesc) {
                return -2;
            }
            [tapDesc setName:@"LAZUR System Tap"];
            [tapDesc setPrivate:YES];
            [tapDesc setExclusive:YES];
            [tapDesc setMuteBehavior:CATapUnmuted];

            AudioObjectID tap_id = kAudioObjectUnknown;
            OSStatus status = AudioHardwareCreateProcessTap(tapDesc, &tap_id);
            if (status != noErr) {
                return (int)status;
            }

            AudioStreamBasicDescription format = {0};
            if (read_tap_format(tap_id, &format) != 0) {
                format.mSampleRate = 48000.0;
                format.mBitsPerChannel = 32;
                format.mFormatFlags = kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked;
            }

            NSString *tapUUID = read_tap_uid(tap_id);
            if (!tapUUID) {
                tapUUID = [tapDesc.UUID UUIDString];
            }
            NSDictionary *tapEntry = @{
                @kAudioSubTapUIDKey : tapUUID,
                @kAudioSubTapDriftCompensationKey : @YES,
            };
            NSDictionary *aggDesc = @{
                @kAudioAggregateDeviceNameKey : @"LAZUR Tap Aggregate",
                @kAudioAggregateDeviceUIDKey : @"com.lazur.overlay.tap",
                @kAudioAggregateDeviceIsPrivateKey : @YES,
                @kAudioAggregateDeviceTapListKey : @[ tapEntry ],
                @kAudioAggregateDeviceTapAutoStartKey : @YES,
            };

            AudioObjectID aggregate_id = kAudioObjectUnknown;
            status = AudioHardwareCreateAggregateDevice((__bridge CFDictionaryRef)aggDesc, &aggregate_id);
            if (status != noErr) {
                AudioHardwareDestroyProcessTap(tap_id);
                return (int)status;
            }

            memset(&g_tap, 0, sizeof(g_tap));
            g_tap.callback = callback;
            g_tap.userdata = userdata;
            g_tap.tap_id = tap_id;
            g_tap.aggregate_id = aggregate_id;
            g_tap.format = format;

            status = AudioDeviceCreateIOProcID(aggregate_id, lazur_io_proc, &g_tap, &g_tap.io_proc_id);
            if (status != noErr) {
                AudioHardwareDestroyAggregateDevice(aggregate_id);
                AudioHardwareDestroyProcessTap(tap_id);
                memset(&g_tap, 0, sizeof(g_tap));
                return (int)status;
            }

            status = AudioDeviceStart(aggregate_id, g_tap.io_proc_id);
            if (status != noErr) {
                AudioDeviceDestroyIOProcID(aggregate_id, g_tap.io_proc_id);
                AudioHardwareDestroyAggregateDevice(aggregate_id);
                AudioHardwareDestroyProcessTap(tap_id);
                memset(&g_tap, 0, sizeof(g_tap));
                return (int)status;
            }

            g_tap.running = 1;
            return 0;
        }
    }
    return -3;
}

void lazur_system_audio_stop(void)
{
    if (!g_tap.running) {
        return;
    }

    if (g_tap.io_proc_id) {
        AudioDeviceStop(g_tap.aggregate_id, g_tap.io_proc_id);
        AudioDeviceDestroyIOProcID(g_tap.aggregate_id, g_tap.io_proc_id);
        g_tap.io_proc_id = NULL;
    }
    if (g_tap.aggregate_id != kAudioObjectUnknown) {
        AudioHardwareDestroyAggregateDevice(g_tap.aggregate_id);
        g_tap.aggregate_id = kAudioObjectUnknown;
    }
    if (g_tap.tap_id != kAudioObjectUnknown) {
        if (@available(macOS 14.2, *)) {
            AudioHardwareDestroyProcessTap(g_tap.tap_id);
        }
        g_tap.tap_id = kAudioObjectUnknown;
    }

    g_tap.running = 0;
    g_tap.callback = NULL;
    g_tap.userdata = NULL;
    memset(&g_tap.format, 0, sizeof(g_tap.format));
}

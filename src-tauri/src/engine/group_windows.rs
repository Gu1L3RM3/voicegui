//! Windows: the engine and everything it starts live in a Job Object.
//!
//! Layers against orphan processes:
//! 1. requested stop: close stdin, wait and terminate the job;
//! 2. engine that dies by itself: the rest of the job (worker) is terminated;
//! 3. app that crashes: the system closes our job handle and `KILL_ON_JOB_CLOSE` ends every process in it.

use std::io;
use std::os::windows::io::AsRawHandle;
use std::os::windows::process::CommandExt;
use std::process::{Child, Command};
use std::ptr;
use std::time::Duration;

use windows_sys::Win32::Foundation::{CloseHandle, HANDLE, INVALID_HANDLE_VALUE};
use windows_sys::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
    SetInformationJobObject, TerminateJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
};
use windows_sys::Win32::System::Diagnostics::ToolHelp::{
    CreateToolhelp32Snapshot, Thread32First, Thread32Next, TH32CS_SNAPTHREAD, THREADENTRY32,
};
use windows_sys::Win32::System::Threading::{
    OpenThread, ResumeThread, WaitForSingleObject, CREATE_NEW_PROCESS_GROUP, CREATE_NO_WINDOW,
    CREATE_SUSPENDED, INFINITE, THREAD_SUSPEND_RESUME,
};

/// Exit code given to the processes still in the job when it is terminated.
const KILLED: u32 = 1;

pub struct Group {
    job: HANDLE,
}

// SAFETY: a job handle is a kernel object handle, usable from any thread.
unsafe impl Send for Group {}
unsafe impl Sync for Group {}

/// Before spawning: no console window for the engine (the app has none either), and suspended until it
/// is in the job. The venv `python.exe` is a launcher that starts the real interpreter as a child: if it
/// ran before joining, that child could escape the job.
pub fn prepare(command: &mut Command) {
    command.creation_flags(CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_SUSPENDED);
}

impl Group {
    /// After spawning: puts the (suspended) engine in a new job and lets it run. Every process it starts
    /// inherits the job.
    pub fn attach(child: &mut Child, _watchdog_grace: Duration) -> io::Result<Self> {
        match Self::new_job(child).and_then(|group| resume(child.id()).map(|()| group)) {
            Ok(group) => Ok(group),
            Err(error) => {
                // Without a job we could leave the worker behind: better not to run at all.
                let _ = child.kill();
                let _ = child.wait();
                Err(error)
            }
        }
    }

    fn new_job(child: &Child) -> io::Result<Self> {
        // SAFETY: plain Win32 calls; every pointer refers to a live local value.
        unsafe {
            let job = CreateJobObjectW(ptr::null(), ptr::null());
            if job.is_null() {
                return Err(io::Error::last_os_error());
            }
            let group = Self { job };
            let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            if SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                ptr::from_ref(&limits).cast(),
                size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            ) == 0
            {
                return Err(io::Error::last_os_error());
            }
            if AssignProcessToJobObject(job, child.as_raw_handle() as HANDLE) == 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(group)
        }
    }

    /// Blocks until the engine exits. The process handle stays open (owned by `child`), so the pid is
    /// not reused before `wait`.
    pub fn wait_exit(&self, child: &Child) {
        // SAFETY: the handle belongs to `child`, alive for the whole call.
        unsafe { WaitForSingleObject(child.as_raw_handle() as HANDLE, INFINITE) };
    }

    /// Terminates every process in the job.
    pub fn kill(&self) {
        // SAFETY: `job` is a valid handle until `drop`.
        unsafe { TerminateJobObject(self.job, KILLED) };
    }

    /// No watchdog on Windows: the job does its work.
    pub fn dismiss_watchdog(&self) {}
}

/// Resumes the threads of a process created with `CREATE_SUSPENDED` (std does not expose the thread handle).
fn resume(pid: u32) -> io::Result<()> {
    // SAFETY: plain Win32 calls; `entry` is a live local with `dwSize` set as the API requires.
    unsafe {
        let snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
        if snapshot == INVALID_HANDLE_VALUE {
            return Err(io::Error::last_os_error());
        }
        let mut entry: THREADENTRY32 = std::mem::zeroed();
        entry.dwSize = size_of::<THREADENTRY32>() as u32;
        let mut resumed = 0;
        let mut more = Thread32First(snapshot, &mut entry) != 0;
        while more {
            if entry.th32OwnerProcessID == pid {
                let thread = OpenThread(THREAD_SUSPEND_RESUME, 0, entry.th32ThreadID);
                if !thread.is_null() {
                    if ResumeThread(thread) != u32::MAX {
                        resumed += 1;
                    }
                    CloseHandle(thread);
                }
            }
            more = Thread32Next(snapshot, &mut entry) != 0;
        }
        CloseHandle(snapshot);
        if resumed == 0 {
            return Err(io::Error::other("could not resume the engine process"));
        }
        Ok(())
    }
}

impl Drop for Group {
    fn drop(&mut self) {
        // SAFETY: closed exactly once. With `KILL_ON_JOB_CLOSE` this also ends anything left in the job.
        unsafe { CloseHandle(self.job) };
    }
}

using System;
using System.Threading;
using BeamNG.Cad.Diagnostics;

namespace BeamNG.Cad.FramePipeline
{
    // Process delivers output on reader threads, outside the Task's exception handler.
    // A failed progress sink must not stop pipe draining or replace the worker result.
    internal sealed class WorkerProgress
    {
        private readonly IProgress<string> sink;
        private readonly DiagnosticOperation operation;
        private int reported;

        internal WorkerProgress(IProgress<string> sink, DiagnosticOperation operation)
        {
            this.sink = sink;
            this.operation = operation;
        }

        internal void Report(string line)
        {
            try { sink?.Report(line); }
            catch (Exception error) when (!(error is OutOfMemoryException || error is AccessViolationException))
            {
                if (Interlocked.Exchange(ref reported, 1) == 0)
                    operation?.ReturnCode(DiagnosticStage.ProgressFailed, error.HResult);
            }
        }
    }
}

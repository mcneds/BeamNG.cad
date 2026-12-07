function receipt = beamngJob(python, operation, varargin)
% Call the repository's public job CLI and decode its JSON receipt.
% receipt = beamngJob(python,"job.status",jobId,"--store",store)
% receipt = beamngJob(python,"build.result",jobId,"--store",store)
root = fileparts(fileparts(fileparts(fileparts(mfilename('fullpath')))));
cli = fullfile(root,'beamng.cad','FramePipeline','harness_jobs.py');
allowed = ["test.plan","test.run","test.result","build.run","build.result","sweep.run","sweep.result","job.status","job.cancel"];
if ~isscalar(string(operation)) || ~any(string(operation) == allowed)
    error('beamng:operation','Unknown public job operation.');
end
args = java.util.ArrayList;
args.add(char(python));
args.add('-B');
args.add(cli);
args.add(char(operation));
for i = 1:numel(varargin)
    args.add(char(string(varargin{i})));
end
builder = java.lang.ProcessBuilder(args);
builder.redirectErrorStream(true);
process = builder.start();
reader = java.util.Scanner(process.getInputStream(),'UTF-8');
cleanup = onCleanup(@()reader.close());
reader.useDelimiter('\A');
if ~reader.hasNext()
    error('beamng:empty','No JSON receipt. CLI exit code %d.',process.waitFor());
end
output = char(reader.next());
code = process.waitFor();
try
    receipt = jsondecode(output);
catch
    error('beamng:response','CLI exit code %d. %s',code,output);
end
if code ~= 0 && ~isfield(receipt,'state')
    error('beamng:request','%s',jsonencode(receipt));
end
end
